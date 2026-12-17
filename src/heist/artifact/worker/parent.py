import asyncio
import codecs
from dataclasses import asdict
import os
import json
import logging
from pathlib import Path
import secrets
import sys
from typing import Callable

from heist.artifact.api.models import ArtifactContext, PreparedArtifact, RuntimeConfig
from heist.artifact.worker.process_tree import ProcessTree
from heist.artifact.worker.protocol import VERSION, encode, receive


class SubprocessRunner:
    def __init__(self, config: RuntimeConfig) -> None:
        self.config = config
        self.process: asyncio.subprocess.Process | None = None
        self.tree: ProcessTree | None = None
        self.writer: asyncio.StreamWriter | None = None
        self._kill_requested = False
        self.exit_code: int | None = None
        self.worker_pid: int | None = None

    async def run(
        self, artifact: PreparedArtifact, entry: str, context: ArtifactContext,
        running: Callable[[int], None],
    ) -> tuple[int, str]:
        work = self.config.work_root / context.execution_guid
        work.mkdir(parents=True, exist_ok=False)
        token = secrets.token_hex(32)
        connection = asyncio.get_running_loop().create_future()
        handshakes: set[asyncio.Task] = set()
        drains = []

        async def accept(reader, writer):
            handed_off = False
            try:
                hello = await asyncio.wait_for(receive(reader), self.config.startup_timeout_seconds)
                if hello.get("token") != token or connection.done():
                    raise ValueError("Invalid worker handshake")
                connection.set_result((reader, writer, hello))
                handed_off = True
            except Exception:
                pass
            finally:
                # Cancelled handshakes also own a connection; do not leave it
                # open while Server.wait_closed() waits for all clients.
                if not handed_off:
                    writer.close()
                    try:
                        await writer.wait_closed()
                    except (ConnectionError, OSError):
                        pass

        def connected(reader, writer):
            task = asyncio.create_task(accept(reader, writer))
            handshakes.add(task)
            task.add_done_callback(handshakes.discard)

        server = await asyncio.start_server(connected, "127.0.0.1", 0)
        try:
            port = server.sockets[0].getsockname()[1]
            environment = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
            bootstrap = Path(__file__).with_name("bootstrap.py")
            self.process = await asyncio.create_subprocess_exec(
                sys.executable, "-I", "-B", "-u", str(bootstrap), str(port), token,
                cwd=work, env=environment, stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                start_new_session=sys.platform != "win32",
            )
            drains = [asyncio.create_task(self._drain(stream, work / name, context)) for stream, name in (
                (self.process.stdout, "stdout.log"), (self.process.stderr, "stderr.log"),
            )]
            reader, self.writer, hello = await asyncio.wait_for(connection, self.config.startup_timeout_seconds)
            if (hello.get("version") != VERSION or type(hello.get("pid")) is not int or hello["pid"] <= 0
                    or (sys.platform != "win32" and hello["pid"] != self.process.pid)
                    or hello.get("python") != list(sys.version_info[:3])
                    or Path(hello["sdk_root"]).resolve() != Path(__file__).resolve().parents[3]):
                raise RuntimeError(
                    f"Worker SDK/interpreter identity mismatch: python={hello.get('python')}, "
                    f"sdk={hello.get('sdk_root')}, pid={hello.get('pid')}; expected "
                    f"python={list(sys.version_info[:3])}, sdk={Path(__file__).resolve().parents[3]}, pid={self.process.pid}"
                )
            # Windows venv python.exe can be a redirector with a different worker PID.
            self.tree = ProcessTree(hello["pid"])
            self.worker_pid = hello["pid"]
            if self._kill_requested or context.stop_requested.is_set():
                self.tree.kill()
                return await self.process.wait(), "Stopped before worker initialization"
            spec = asdict(artifact)
            spec["site"] = str(artifact.site)
            self.writer.write(encode({
                "type": "execute", "artifact": spec, "guid": context.execution_guid,
                "entry": entry, "arguments": context.arguments,
                "log_context": context.log_context,
                "scheme": context.scheme.to_dict() if context.scheme is not None else None,
            }))
            await self.writer.drain()
            if context.stop_requested.is_set():
                await self.request_stop()
            message = await asyncio.wait_for(receive(reader), self.config.startup_timeout_seconds)
            if message.get("type") != "running":
                raise RuntimeError(message.get("error", "Worker failed to start"))
            running(hello["pid"])
            message = await receive(reader)
            code = await asyncio.wait_for(self.process.wait(), self.config.startup_timeout_seconds)
            if message.get("type") != "result":
                raise RuntimeError(message.get("error", "Worker protocol failure"))
            if type(message.get("exit_code")) is not int or code != message["exit_code"]:
                raise RuntimeError("Worker result disagrees with OS exit code")
            return code, str(message.get("error", ""))
        finally:
            server.close()
            for task in handshakes:
                task.cancel()
            await asyncio.gather(*handshakes, return_exceptions=True)
            if self.tree is not None:
                self.tree.close()
                self.tree = None
            if self.process is not None:
                if self.process.returncode is None:
                    try:
                        await asyncio.wait_for(self.process.wait(), 1)
                    except asyncio.TimeoutError:
                        try:
                            self.process.kill()
                        except ProcessLookupError:
                            pass
                self.exit_code = await self.process.wait()
            if self.writer is not None:
                self.writer.close()
                try:
                    await self.writer.wait_closed()
                except (ConnectionError, OSError):
                    pass
            await asyncio.gather(*drains)
            # Python 3.13+ waits for accepted connections as well as the
            # listener. Closing our writer after this await deadlocks cleanup.
            await server.wait_closed()

    async def _drain(self, stream: asyncio.StreamReader, path: Path, context: ArtifactContext) -> None:
        remaining = self.config.log_limit_bytes
        failure = None
        output = None
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        pending = ""
        cap_reported = False

        def emit(line, truncated=False):
            level, message, exception = logging.INFO, line, ""
            try:
                value = json.loads(line)
                if isinstance(value, dict) and value.get("schema_version") == 1 and isinstance(value.get("message"), str):
                    message = value["message"]
                    level = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}.get(value.get("level"), 20)
                    exception = str(value.get("exception") or "")
                    truncated |= bool(value.get("truncated"))
            except (ValueError, TypeError):
                pass
            context.logger.log(level, "%s", message, extra={
                "log_stream": path.stem, "remote_exception": exception, "log_truncated": truncated,
                "pinecone_context": {"os_pid": self.worker_pid},
            })

        try:
            output = path.open("wb")
        except OSError as exc:
            failure = exc
            context.logger.warning("Raw output file unavailable: %s", exc)
        try:
            while chunk := await stream.read(65536):
                if remaining > 0 and failure is None:
                    try:
                        output.write(chunk[:remaining])
                        output.flush()
                        remaining -= min(remaining, len(chunk))
                    except OSError as exc:
                        failure = exc
                        context.logger.warning("Raw output write failed: %s", exc)
                if remaining == 0 and not cap_reported:
                    cap_reported = True
                    context.logger.warning("Raw %s reached its byte limit; structured capture continues", path.name)
                pending += decoder.decode(chunk)
                while "\n" in pending or len(pending) >= 65536:
                    end = pending.find("\n")
                    if 0 <= end < 65536:
                        emit(pending[:end].rstrip("\r"))
                        pending = pending[end + 1:]
                    else:
                        emit(pending[:32768], truncated=True)
                        pending = pending[32768:]
            pending += decoder.decode(b"", final=True)
            if pending:
                emit(pending)
        finally:
            if output is not None:
                output.close()

    async def request_stop(self) -> None:
        if self.writer is not None and not self.writer.is_closing():
            try:
                self.writer.write(encode({"type": "stop"}))
                await self.writer.drain()
            except (ConnectionError, OSError):
                pass

    async def kill(self) -> None:
        self._kill_requested = True
        if self.tree is not None:
            self.tree.kill()
