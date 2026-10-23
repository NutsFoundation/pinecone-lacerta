import asyncio
import json
import time
from urllib.parse import urlsplit

from heist.artifact import ArtifactExecution, ArtifactRef, ArtifactRuntime, ExecutionMode, PreparedArtifact, TerminationReason
from heist.artifact.api.models import positive_seconds
from heist.manhattan.processor.scheme import load_task_scheme
from odin.proc.image import ProcessCommand, ProcessSnapshot
from pinecone.logging import context_logger


class PythonArtifactImage:
    """Odin adapter; remote callers cannot select InProcess execution."""

    def __init__(self, runtime: ArtifactRuntime, *, manhattan=None) -> None:
        self.runtime = runtime
        self.manhattan = manhattan

    def supports(self, command: ProcessCommand) -> bool:
        return urlsplit(command.image_address).path.lower().endswith(".whl")

    async def create(self, command: ProcessCommand) -> "PythonArtifactProcess":
        if command.environment or command.working_directory:
            raise ValueError("Remote artifact environment/cwd overrides are not supported")
        options = {}
        allowed = {
            "artifact.sha256", "artifact.entry", "artifact.arguments", "artifact.timeoutSeconds",
            "heistTaskGuid", "insRootGuid", "foremanInstanceGuid", "foremanInstanceName",
        }
        for argument in command.arguments:
            key, separator, value = argument.removeprefix("--").partition("=")
            if not separator or key not in allowed:
                raise ValueError(f"Unsupported artifact startup key: {key}")
            if key in options:
                if options[key] != value:
                    raise ValueError(f"Conflicting duplicate artifact startup key: {key}")
                continue
            options[key] = value
        reference = ArtifactRef(command.image_address, options.get("artifact.sha256", ""))
        arguments = json.loads(options.get("artifact.arguments", "{}"))
        if not isinstance(arguments, dict):
            raise ValueError("artifact.arguments must be a JSON object")
        timeout = float(options["artifact.timeoutSeconds"]) if "artifact.timeoutSeconds" in options else None
        if timeout is not None:
            positive_seconds(timeout)
        entry = options.get("artifact.entry", "main")
        log_context = {"remote_process_pid": command.pid}
        for key, field in (("heistTaskGuid", "shadow_task_guid"), ("insRootGuid", "ins_root_guid"),
                           ("foremanInstanceGuid", "instance_guid"), ("foremanInstanceName", "instance_name")):
            if options.get(key):
                log_context[field] = options[key]
        return PythonArtifactProcess(self.runtime, command.pid, reference, entry, arguments, timeout, log_context,
                                     manhattan=self.manhattan, task_guid=options.get("heistTaskGuid"))


class PythonArtifactProcess:
    def __init__(
        self, runtime: ArtifactRuntime, pid: str, reference: ArtifactRef, entry: str,
        arguments: dict, timeout: float | None, log_context: dict | None = None,
        *, manhattan=None, task_guid: str | None = None,
    ) -> None:
        self.runtime, self.pid, self.reference = runtime, pid, reference
        self.artifact: PreparedArtifact | None = None
        self.entry, self.arguments, self.timeout = entry, arguments, timeout
        self.log_context = dict(log_context or {})
        self.manhattan, self.task_guid = manhattan, task_guid
        self.logger = context_logger(runtime.logger, **self.log_context)
        self._execution: ArtifactExecution | None = None
        self._lock = asyncio.Lock()
        self._terminal = asyncio.Event()
        self._before_start_result: ProcessSnapshot | None = None
        self._signal_name: str | None = None

    async def start(self) -> None:
        async with self._lock:
            if self._execution is not None or self._before_start_result is not None:
                return
            try:
                self.logger.info("Preparing artifact: entry=%s sha256=%s", self.entry, self.reference.sha256)
                scheme = await load_task_scheme(self.manhattan, self.task_guid)
                self.artifact = await self.runtime.prepare(self.reference)
                self.artifact.entry(self.entry)
                self._execution = await self.runtime.start(
                    self.artifact, entry=self.entry, mode=ExecutionMode.Subprocess,
                    arguments=self.arguments, timeout_seconds=self.timeout,
                    log_context=self.log_context, scheme=scheme,
                )
            except Exception as error:
                self.logger.exception("Artifact preparation failed")
                self._before_start_result = ProcessSnapshot(
                    self.pid, "Error", finish_time_millis=time.time_ns() // 1_000_000,
                    termination_status="InitFailure", message=f"{type(error).__name__}: {error}",
                )
            self._terminal.set()

    def snapshot(self) -> ProcessSnapshot:
        if self._before_start_result is not None:
            return self._before_start_result
        if self._execution is None:
            return ProcessSnapshot(self.pid, "Created")
        result = self._execution.result
        if result is None:
            return ProcessSnapshot(self.pid, "Activated", self._execution.start_time_millis)
        cause = {
            TerminationReason.Completed: "Expected", TerminationReason.Failed: "Error",
            TerminationReason.InitFailure: "InitFailure", TerminationReason.Cancelled: "SignalApoptosis",
            TerminationReason.TimedOut: "Error", TerminationReason.Killed: "SignalElimination",
        }[result.reason]
        if self._signal_name == "SIGINT":
            cause = "SignalInterrupted"
        successful = result.reason == TerminationReason.Completed
        return ProcessSnapshot(
            self.pid, "Terminated" if successful else "Error", result.start_time_millis,
            result.finish_time_millis, (result.exit_code + 2**31) % 2**32 - 2**31,
            result.error or result.reason.value, cause,
        )

    def release(self) -> None:
        if not self.snapshot().terminal:
            raise RuntimeError("Cannot release an active artifact process")
        if self._execution is not None:
            self.runtime.forget(self._execution.guid)

    async def wait(self) -> ProcessSnapshot:
        await self._terminal.wait()
        if self._execution is not None:
            await self._execution.wait()
        return self.snapshot()

    async def signal(self, name: str, grace_seconds: float) -> ProcessSnapshot:
        if name not in ("SIGTERM", "SIGINT", "SIGKILL"):
            raise ValueError(f"Unsupported process signal: {name}")
        positive_seconds(grace_seconds)
        async with self._lock:
            if self.snapshot().terminal:
                return self.snapshot()
            self._signal_name = name
            if self._execution is None:
                self._before_start_result = ProcessSnapshot(
                    self.pid, "Error", finish_time_millis=time.time_ns() // 1_000_000,
                    termination_status={"SIGINT": "SignalInterrupted", "SIGTERM": "SignalApoptosis", "SIGKILL": "SignalElimination"}[name],
                    message="Stopped before start",
                )
                self._terminal.set()
            elif name == "SIGKILL":
                await self._execution.kill()
            else:
                await self._execution.stop(grace_seconds=grace_seconds)
            return self.snapshot()
