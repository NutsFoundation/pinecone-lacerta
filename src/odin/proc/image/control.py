import asyncio
from collections.abc import Awaitable, Callable
import logging

from odin.proc.image.contracts import ProcessCommand, ProcessSnapshot
from odin.proc.image.manager import ProcessImageManager
from odin.protocol.generated import remote_process_lifecycle_pb2 as wire


class ProcessImageControl:
    """Image command dispatch, independent of the lifetime of a control stream."""

    supports_terminal_delivery = True

    def __init__(self, manager: ProcessImageManager) -> None:
        self.manager = manager
        self.started: dict[str, str] = {}

    def session(self, send: Callable[[int, str, object], Awaitable[None]]) -> "ImageControlSession":
        return ImageControlSession(self, send)


class ImageControlSession:
    def __init__(self, control: ProcessImageControl, send) -> None:
        self.control, self.send = control, send
        self._commands: set[asyncio.Task] = set()
        self._monitors: dict[str, asyncio.Task] = {}
        self._replay_task = None

    def resume(self) -> None:
        self._prune_forgotten()
        for pid, correlation in tuple(self.control.started.items()):
            self._monitor(pid, correlation)
        if self._replay_task is None:self._replay_task=asyncio.create_task(self._replay())

    async def _replay(self):
        manager = self.control.manager
        delivery = getattr(manager, "terminal_delivery", None)
        if delivery is not None:
            # Exactly one recovery owner per session. A custom driver decides whether
            # an archived notification needs to be sent again, before any wire traffic.
            await delivery.run(manager.journal, self._resend)
            return
        # Bounded indexed journal reads; execution history is never loaded in memory.
        while True:
            for row in self.control.manager.journal.pending():
                try:
                    from .journal import ArchivedProcess
                    snapshot=ArchivedProcess(row).snapshot()
                    if row['correlation']:await self.send(wire.PROCESS_TERMINATED,row['correlation'],self._meta(snapshot))
                    confirm=getattr(self.control.manager,'confirm_terminal',None)
                    if confirm and await confirm(row,snapshot):
                        self.control.manager.journal.acknowledge(row['pid'])
                    else:self.control.manager.journal.defer(row['pid'])
                except asyncio.CancelledError:raise
                except Exception:
                    self.control.manager.journal.defer(row['pid'])
            await asyncio.sleep(60)

    async def _resend(self, row, snapshot: ProcessSnapshot) -> None:
        if row["correlation"] and row["pid"] not in self._monitors:
            await self.send(wire.PROCESS_TERMINATED, row["correlation"], self._meta(snapshot))

    def _prune_forgotten(self) -> None:
        for pid in tuple(self.control.started):
            if not self.control.manager.contains(pid):
                del self.control.started[pid]
                task = self._monitors.pop(pid, None)
                if task is not None:
                    task.cancel()

    async def submit(self, frame: wire.RemoteProcessControlFrame) -> None:
        self._prune_forgotten()
        if len(self._commands) >= 64:
            await self.send(wire.ERROR, frame.correlation_guid or frame.frame_guid,
                            wire.ErrorFrame(error_code="PROCESS_BUSY", message="Too many pending process commands"))
            return
        task = asyncio.create_task(self._handle(frame))
        self._commands.add(task)
        task.add_done_callback(self._completed)

    def _completed(self, task: asyncio.Task) -> None:
        self._commands.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logging.getLogger(__name__).warning("Process response could not be sent: %s", task.exception())

    def _monitor(self, pid: str, correlation: str) -> None:
        if pid not in self._monitors:
            self.control.manager.journal.correlation(pid,correlation)
            task = asyncio.create_task(self._report_termination(pid, correlation))
            self._monitors[pid] = task
            task.add_done_callback(self._completed)
            def retire(finished):
                if self._monitors.get(pid) is finished:self._monitors.pop(pid,None)
                # Closing a transport cancels its waiter, not the execution.
                # Keep active ownership for the next session to resume. Once
                # archived, durable replay owns delivery even if send failed.
                row = self.control.manager.journal.get(pid)
                if row and row['snapshot'] is not None:
                    self.control.started.pop(pid,None)
            task.add_done_callback(retire)

    async def _report_termination(self, pid: str, correlation: str) -> None:
        handle = await self.control.manager.get(pid)
        result = await handle.wait()
        self.control.manager.archive(pid,correlation)
        await self.send(wire.PROCESS_TERMINATED, correlation, self._meta(result))
        delivery = getattr(self.control.manager, "terminal_delivery", None)
        if delivery is not None:
            delivery.submitted(pid)

    async def _handle(self, frame) -> None:
        correlation = frame.correlation_guid or frame.frame_guid
        manager = self.control.manager
        try:
            if not frame.frame_guid:
                raise ValueError("Process command frame_guid is required")
            kind = frame.frame_type
            if kind in (wire.CREATE_REMOTE_PROCESS, wire.VITALIZE_REMOTE_PROCESS):
                if not frame.HasField("uprocess_mirror"):
                    raise ValueError("Process mirror is required")
                mirror = frame.uprocess_mirror
                handle = await manager.create(ProcessCommand(
                    mirror.pid, mirror.process_name, mirror.image_path, tuple(mirror.arguments),
                    tuple(sorted(mirror.environment.items())), mirror.working_directory,
                ), frame.frame_guid)
                if kind == wire.VITALIZE_REMOTE_PROCESS:
                    if not manager.accepting:
                        raise RuntimeError("Processor is stopping")
                    await handle.start()
                result = handle.snapshot()
                if kind == wire.VITALIZE_REMOTE_PROCESS:
                    self.control.started[result.pid] = correlation
                await self.send(wire.COMMAND_RESULT, correlation, wire.CommandResult(
                    success=True, message="Process accepted", process_runtime_meta=self._meta(result),
                ))
                if kind == wire.VITALIZE_REMOTE_PROCESS:
                    self._monitor(result.pid, correlation)
            elif kind in (wire.CONTAIN_PROCESS, wire.HAS_OWN_PROCESS):
                await self.send(wire.COMMAND_RESULT, correlation, wire.CommandResult(
                    success=manager.contains(frame.process_id.pid), message="Process ownership query",
                ))
            elif kind in (wire.START_REMOTE_PROCESS, wire.QUERY_PROCESS_RUNTIME_META, wire.SIGNAL_REMOTE_PROCESS):
                pid = frame.process_signal.pid if kind == wire.SIGNAL_REMOTE_PROCESS else frame.process_id.pid
                handle = await manager.get(pid)
                if kind == wire.QUERY_PROCESS_RUNTIME_META:
                    await self.send(wire.PROCESS_RUNTIME_META, correlation, self._meta(handle.snapshot()))
                else:
                    if kind == wire.START_REMOTE_PROCESS:
                        if not manager.accepting:
                            raise RuntimeError("Processor is stopping")
                        await handle.start()
                        result = handle.snapshot()
                    else:
                        signal = frame.process_signal
                        if signal.grace_timeout_millis < 0:
                            raise ValueError("Signal grace timeout cannot be negative")
                        result = await handle.signal(signal.signal or "SIGTERM", (signal.grace_timeout_millis or 5000) / 1000)
                    self.control.started[pid] = correlation
                    await self.send(wire.COMMAND_RESULT, correlation, wire.CommandResult(
                        success=True, message="Process command accepted", process_runtime_meta=self._meta(result),
                    ))
                    self._monitor(pid, correlation)
            else:
                await self.send(wire.ERROR, correlation, wire.ErrorFrame(
                    error_code="UNSUPPORTED_COMMAND", message=f"Unsupported process command: {kind}",
                ))
        except Exception as exc:
            await self.send(wire.COMMAND_RESULT, correlation, wire.CommandResult(
                success=False, message=f"{type(exc).__name__}: {exc}",
            ))

    @staticmethod
    def _meta(snapshot: ProcessSnapshot) -> wire.ProcessRuntimeMeta:
        return wire.ProcessRuntimeMeta(
            pid=snapshot.pid, status=snapshot.status, start_time_millis=snapshot.start_time_millis,
            finish_time_millis=snapshot.finish_time_millis, exit_code=snapshot.exit_code,
            message=snapshot.message, termination_status=snapshot.termination_status,
        )

    async def close(self) -> None:
        tasks = tuple(self._commands) + tuple(self._monitors.values()) + ((self._replay_task,) if self._replay_task else ())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
