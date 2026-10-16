from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import re
import signal
import sys
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

from heist.artifact.worker.process_tree import ProcessTree
from odin.proc.image import ProcessCommand, ProcessHandle, ProcessImage, ProcessSnapshot


@dataclass(frozen=True)
class ScriptImageConfig:
    image_address: str
    definition_url: str
    python_executable: str = sys.executable
    workspace_root: Path = Path("./system/temp/odin/script/workspace")
    output_root: Path = Path("./system/logs/odin/script/output")
    default_timeout_seconds: float | None = None
    cleanup_on_exit: bool = True

    def __post_init__(self) -> None:
        if not self.image_address.strip():
            raise ValueError("script image_address is required")
        if not self.definition_url.strip():
            raise ValueError("script definition_url is required")
        if self.default_timeout_seconds is not None and self.default_timeout_seconds <= 0:
            raise ValueError("default_timeout_seconds must be positive")
        object.__setattr__(self, "workspace_root", Path(self.workspace_root).resolve())
        object.__setattr__(self, "output_root", Path(self.output_root).resolve())


@dataclass(frozen=True)
class ScriptDefinition:
    guid: str
    task_name: str
    runtime: str
    entrypoint: str
    source_mode: str
    content: str
    timeout_millis: int = 0


class PythonScriptImage(ProcessImage):
    """Odin adapter for the existing Uniform Script definition protocol."""

    def __init__(self, config: ScriptImageConfig, *, logger: logging.Logger | None = None) -> None:
        self.config = config
        self.logger = logger or logging.getLogger(__name__)

    def supports(self, command: ProcessCommand) -> bool:
        return command.image_address in {
            self.config.image_address,
            self.config.image_address.rstrip("/"),
        }

    async def create(self, command: ProcessCommand) -> "PythonScriptProcess":
        options = _parse_arguments(command.arguments)
        script_guid = options.get("odin.script.guid")
        if not script_guid:
            raise ValueError("uniform script guid not found; missing odin.script.guid")
        runtime = _normalize_runtime(options.get("odin.script.runtime", "python"))
        if runtime != "python":
            raise ValueError(f"Python processor does not support script runtime: {runtime}")
        definition = await asyncio.to_thread(self._fetch_definition, script_guid)
        if definition.runtime and _normalize_runtime(definition.runtime) != runtime:
            raise ValueError(f"Script definition runtime is not Python: {definition.runtime}")
        entrypoint = options.get("odin.script.entrypoint") or definition.entrypoint or "main.py"
        timeout = _timeout_seconds(options.get("odin.script.timeoutMillis"), definition.timeout_millis)
        if timeout is None:
            timeout = self.config.default_timeout_seconds
        environment = dict(command.environment)
        return PythonScriptProcess(
            command,
            self.config,
            definition,
            entrypoint,
            timeout,
            environment,
            logger=self.logger,
        )

    def _fetch_definition(self, guid: str) -> ScriptDefinition:
        endpoint = urlsplit(self.config.definition_url)
        if endpoint.scheme not in {"http", "https"} or not endpoint.netloc:
            raise ValueError("script definition_url must be an HTTP(S) URL")
        query = dict(_query_pairs(endpoint.query))
        query["guid"] = guid
        url = endpoint._replace(query=urlencode(query)).geturl()
        with urlopen(url, timeout=10) as response:
            if response.status < 200 or response.status >= 300:
                raise RuntimeError(f"script definition returned HTTP {response.status}")
            payload = json.loads(response.read().decode("utf-8"))
        if payload.get("success") is False:
            raise RuntimeError(
                f"script definition provider rejected {guid}: "
                f"{payload.get('message') or payload.get('msg') or 'unknown error'}"
            )
        data = payload.get("data", payload)
        if not isinstance(data, dict) or not data.get("content"):
            raise LookupError(f"script definition not found: {guid}")
        return ScriptDefinition(
            guid=str(data.get("guid") or guid),
            task_name=str(data.get("name") or "script"),
            runtime=str(data.get("runtime") or "python"),
            entrypoint=str(data.get("entrypoint") or "main.py"),
            source_mode=str(data.get("sourceMode") or "INLINE"),
            content=str(data["content"]),
            timeout_millis=int(data.get("timeoutMillis") or 0),
        )


class PythonScriptProcess(ProcessHandle):
    def __init__(
        self,
        command: ProcessCommand,
        config: ScriptImageConfig,
        definition: ScriptDefinition,
        entrypoint: str,
        timeout_seconds: float | None,
        environment: dict[str, str],
        *,
        logger: logging.Logger,
    ) -> None:
        self.command = command
        self.config = config
        self.definition = definition
        self.entrypoint = _safe_entrypoint(entrypoint)
        self.timeout_seconds = timeout_seconds
        self.environment = environment
        self.logger = logger
        self.process: asyncio.subprocess.Process | None = None
        self._stdout_file = None
        self._stderr_file = None
        self.tree: ProcessTree | None = None
        self.result: ProcessSnapshot | None = None
        self._done = asyncio.Event()
        self._signal_name = ""
        self._worker: asyncio.Task[None] | None = None
        self._deadline: asyncio.Task[None] | None = None
        self._stop_lock = asyncio.Lock()
        self.workspace = config.workspace_root / _safe_segment(definition.task_name) / _safe_segment(command.pid)
        self.output = config.output_root / _safe_segment(definition.task_name) / _safe_segment(command.pid)

    async def start(self) -> None:
        if self.process is not None or self.result is not None:
            return
        try:
            self.workspace.mkdir(parents=True, exist_ok=True)
            self.output.mkdir(parents=True, exist_ok=True)
            entrypoint = self.workspace / self.entrypoint
            entrypoint.parent.mkdir(parents=True, exist_ok=True)
            entrypoint.write_text(self.definition.content, encoding="utf-8", newline="")
            env = os.environ.copy()
            env.update(self.environment)
            working_directory = self.command.working_directory or str(self.workspace)
            self._stdout_file = (self.output / "stdout.log").open("wb")
            self._stderr_file = (self.output / "stderr.log").open("wb")
            script_arguments = tuple(
                item for item in self.command.arguments
                if not (item.removeprefix("--").startswith("odin.script."))
            )
            self.process = await asyncio.create_subprocess_exec(
                self.config.python_executable,
                str(entrypoint),
                *script_arguments,
                cwd=working_directory,
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=self._stdout_file,
                stderr=self._stderr_file,
                start_new_session=sys.platform != "win32",
            )
            if sys.platform == "win32":
                self.tree = ProcessTree(self.process.pid)
            self._worker = asyncio.create_task(self._wait_process())
            if self.timeout_seconds is not None:
                self._deadline = asyncio.create_task(self._timeout())
        except BaseException as error:
            for stream in (self._stdout_file, self._stderr_file):
                if stream is not None:
                    stream.close()
            self.result = ProcessSnapshot(
                self.command.pid,
                "Error",
                finish_time_millis=_now_millis(),
                exit_code=-1,
                message=f"{type(error).__name__}: {error}",
                termination_status="InitFailure",
            )
            self._done.set()
            raise

    def snapshot(self) -> ProcessSnapshot:
        if self.result is not None:
            return self.result
        if self.process is None:
            return ProcessSnapshot(self.command.pid, "Created")
        return ProcessSnapshot(self.command.pid, "Activated", start_time_millis=0)

    async def wait(self) -> ProcessSnapshot:
        await self._done.wait()
        assert self.result is not None
        return self.result

    async def signal(self, name: str, grace_seconds: float) -> ProcessSnapshot:
        if name not in {"SIGTERM", "SIGINT", "SIGKILL"}:
            raise ValueError(f"Unsupported process signal: {name}")
        if grace_seconds <= 0:
            raise ValueError("grace_seconds must be positive")
        async with self._stop_lock:
            if self.result is not None:
                return self.result
            self._signal_name = name
            if self.process is None:
                self.result = ProcessSnapshot(
                    self.command.pid,
                    "Error",
                    finish_time_millis=_now_millis(),
                    message="Stopped before script startup",
                    termination_status=_termination_for(name),
                )
                self._done.set()
                return self.result
            if name == "SIGKILL":
                self._kill_process()
            else:
                self.process.terminate()
            try:
                await asyncio.wait_for(self.wait(), grace_seconds)
            except asyncio.TimeoutError:
                self._kill_process()
                await self.wait()
            return self.result

    def release(self) -> None:
        if self.result is None:
            raise RuntimeError("Cannot release an active script process")
        if self.config.cleanup_on_exit:
            import shutil
            shutil.rmtree(self.workspace, ignore_errors=True)

    async def _wait_process(self) -> None:
        assert self.process is not None
        start = _now_millis()
        code = await self.process.wait()
        if self._deadline is not None:
            self._deadline.cancel()
        status = "Terminated" if code == 0 and not self._signal_name else "Error"
        termination = "Expected" if code == 0 and not self._signal_name else _termination_for(self._signal_name)
        self.result = ProcessSnapshot(
            self.command.pid,
            status,
            start_time_millis=start,
            finish_time_millis=_now_millis(),
            exit_code=code,
            message="" if code == 0 else f"script exited with code {code}",
            termination_status=termination,
        )
        if self.tree is not None:
            self.tree.close()
            self.tree = None
        for stream in (self._stdout_file, self._stderr_file):
            if stream is not None:
                stream.close()
        self._stdout_file = self._stderr_file = None
        self._done.set()

    async def _timeout(self) -> None:
        assert self.timeout_seconds is not None
        await asyncio.sleep(self.timeout_seconds)
        if self.result is None:
            self._signal_name = "SIGTERM"
            self._kill_process()

    def _kill_process(self) -> None:
        if self.tree is not None:
            self.tree.kill()
        elif self.process is not None:
            try:
                self.process.kill()
            except ProcessLookupError:
                pass


def _parse_arguments(arguments: tuple[str, ...]) -> dict[str, str]:
    values: dict[str, str] = {}
    for item in arguments:
        raw = item[2:] if item.startswith("--") else item
        key, separator, value = raw.partition("=")
        if not separator or not key.startswith("odin.script."):
            continue
        if key in values and values[key] != value:
            raise ValueError(f"Conflicting duplicate script argument: {key}")
        values[key] = value
    return values


def _query_pairs(query: str):
    from urllib.parse import parse_qsl
    return parse_qsl(query, keep_blank_values=True)


def _normalize_runtime(value: str) -> str:
    value = value.strip().lower()
    return "python" if value == "python3" else value


def _timeout_seconds(argument: str | None, definition_millis: int) -> float | None:
    if argument is not None:
        millis = int(argument)
    else:
        millis = definition_millis
    return None if millis == 0 else millis / 1000


def _safe_entrypoint(value: str) -> str:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("script entrypoint must stay inside the script workspace")
    return str(path).replace("\\", "/")


def _safe_segment(value: str) -> str:
    result = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return result or "script"


def _termination_for(signal_name: str) -> str:
    return {
        "SIGINT": "SignalInterrupted",
        "SIGTERM": "SignalApoptosis",
        "SIGKILL": "SignalElimination",
    }.get(signal_name, "Error")


def _now_millis() -> int:
    return time.time_ns() // 1_000_000
