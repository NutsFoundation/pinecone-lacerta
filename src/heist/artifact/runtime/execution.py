import asyncio
import time
from typing import TYPE_CHECKING

from heist.artifact.api.models import (
    ArtifactContext, ArtifactResult, ExecutionMode, ExecutionState, PreparedArtifact,
    RuntimeConfig, TerminationReason, positive_seconds,
)
from heist.artifact.runtime.loading import invoke, load_entry
from pinecone.logging import bind_context

if TYPE_CHECKING:
    from heist.artifact.worker.parent import SubprocessRunner


class ArtifactExecution:
    def __init__(
        self, artifact: PreparedArtifact, entry: str, mode: ExecutionMode, context: ArtifactContext,
        config: RuntimeConfig, slots: asyncio.Semaphore, timeout_seconds: float | None,
    ) -> None:
        self.artifact, self.entry, self.mode, self.context = artifact, entry, mode, context
        self.state = ExecutionState.Pending
        self.result: ArtifactResult | None = None
        self.os_pid: int | None = None
        self.start_time_millis = 0
        self._config, self._slots = config, slots
        self._done = asyncio.Event()
        self._started = asyncio.Event()
        self._stop_lock = asyncio.Lock()
        self._reason: TerminationReason | None = None
        self._business: asyncio.Task | None = None
        self._runner: SubprocessRunner | None = None
        self._task = asyncio.create_task(self._drive(), name=f"artifact:{self.guid}")
        self._timer = asyncio.create_task(self._deadline(timeout_seconds)) if timeout_seconds is not None else None

    @property
    def guid(self) -> str:
        return self.context.execution_guid

    async def wait(self) -> ArtifactResult:
        await self._done.wait()
        assert self.result is not None
        return self.result

    async def wait_started(self) -> None:
        await self._started.wait()
        if self.result is not None and not self.start_time_millis:
            raise RuntimeError(self.result.error or f"Artifact never started: {self.result.reason.value}")

    def _mark_running(self, os_pid: int | None = None) -> None:
        self.os_pid = os_pid
        self.start_time_millis = time.time_ns() // 1_000_000
        if not self.context.stop_requested.is_set():
            self.state = ExecutionState.Running
        self._started.set()
        self.context.logger.info("Artifact running", extra={"pinecone_context": {"os_pid": os_pid}})

    async def _drive(self) -> None:
        acquired = False
        acquire = asyncio.create_task(self._slots.acquire())
        stopped = asyncio.create_task(self.context.stop_requested.wait())
        code, error = 0, ""
        reason = TerminationReason.Completed
        try:
            done, _ = await asyncio.wait((acquire, stopped), return_when=asyncio.FIRST_COMPLETED)
            if acquire in done:
                acquired = True
            else:
                acquire.cancel()
                await asyncio.gather(acquire, return_exceptions=True)
                acquired = not acquire.cancelled() and acquire.exception() is None
            if not self.context.stop_requested.is_set():
                if self.mode == ExecutionMode.InProcess:
                    with bind_context(**self.context.log_context):
                        function = load_entry(self.artifact, self.entry)
                        self._mark_running()
                        self._business = asyncio.create_task(invoke(function, self.context))
                    code, error = await self._business
                else:
                    from heist.artifact.worker.parent import SubprocessRunner
                    self._runner = SubprocessRunner(self._config)
                    code, error = await self._runner.run(self.artifact, self.entry, self.context, self._mark_running)
                if code or error:
                    reason = TerminationReason.Failed
        except asyncio.CancelledError:
            reason = TerminationReason.Cancelled
        except BaseException as exc:
            reason = TerminationReason.Failed if self.start_time_millis else TerminationReason.InitFailure
            code, error = 1, f"{type(exc).__name__}: {exc}"
        finally:
            if not acquire.done():
                acquire.cancel()
                await asyncio.gather(acquire, return_exceptions=True)
            stopped.cancel()
            await asyncio.gather(stopped, return_exceptions=True)
            if acquired:
                self._slots.release()
            if self._timer is not None and self._timer is not asyncio.current_task():
                self._timer.cancel()
            reason = self._reason or reason
            if self._runner is not None and self._runner.exit_code is not None:
                code = self._runner.exit_code
            self.result = ArtifactResult(
                self.guid, reason, code, self.start_time_millis, time.time_ns() // 1_000_000, error, self.os_pid,
            )
            self.state = ExecutionState.Finished
            self.context.logger.log(
                20 if reason == TerminationReason.Completed else 40,
                "Artifact finished: reason=%s exit_code=%s", reason.value, code,
                extra={"remote_exception": error, "pinecone_context": {"os_pid": self.os_pid}},
            )
            self._started.set()
            self._done.set()

    async def _deadline(self, seconds: float) -> None:
        try:
            await asyncio.sleep(seconds)
            await self.stop(reason=TerminationReason.TimedOut)
        except (asyncio.CancelledError, TimeoutError):
            pass

    async def stop(
        self, *, grace_seconds: float | None = None, reason: TerminationReason = TerminationReason.Cancelled,
    ) -> ArtifactResult:
        grace = self._config.stop_grace_seconds if grace_seconds is None else grace_seconds
        positive_seconds(grace)
        async with self._stop_lock:
            if self.result is not None:
                return self.result
            self._reason = self._reason or reason
            self.state = ExecutionState.Stopping
            self.context.stop_requested.set()
            if self._runner is not None:
                await self._runner.request_stop()
            if await self._wait_bounded(grace):
                return await self.wait()
            if self.mode == ExecutionMode.Subprocess:
                if self._runner is not None:
                    await self._runner.kill()
            elif self._business is not None:
                self._business.cancel()
            if not await self._wait_bounded(grace):
                raise TimeoutError(f"Artifact {self.guid} did not stop; execution remains owned and active")
            return await self.wait()

    async def kill(self) -> ArtifactResult:
        if self.mode != ExecutionMode.Subprocess:
            raise RuntimeError("InProcess execution cannot be killed without killing its host")
        if self.result is None:
            self._reason = TerminationReason.Killed
            self.state = ExecutionState.Stopping
            self.context.stop_requested.set()
            if self._runner is not None:
                await self._runner.kill()
        if not await self._wait_bounded(self._config.startup_timeout_seconds):
            raise TimeoutError("Worker termination did not complete")
        return await self.wait()

    async def _wait_bounded(self, seconds: float) -> bool:
        try:
            await asyncio.wait_for(self._done.wait(), seconds)
            return True
        except asyncio.TimeoutError:
            return False
