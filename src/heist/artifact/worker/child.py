import asyncio
import logging
import os
from pathlib import Path
import signal
import socket
import sys
import threading
import traceback

from heist.artifact.api.models import ArtifactContext, PreparedArtifact
from heist.artifact.runtime.loading import invoke, load_entry
from heist.artifact.worker.protocol import VERSION, encode, receive_blocking
from heist.scheme import SchemeSnapshot
from pinecone.logging import bind_context, configure_worker_logging, context_logger
from pinecone.logging.context import clean_context


async def execute(connection: socket.socket, request: dict) -> int:
    spec = request["artifact"]
    artifact = PreparedArtifact(
        spec["sha256"], Path(spec["site"]), spec["name"], spec["version"],
        tuple(tuple(item) for item in spec["entry_points"]), tuple(spec["top_levels"]),
    )
    configure_worker_logging()
    identity = {**clean_context(request.get("log_context")), "execution_guid": request["guid"]}
    context = ArtifactContext(request["guid"], request["arguments"],
                              context_logger(logging.getLogger("heist.worker"), **identity), log_context=identity,
                              scheme=SchemeSnapshot.from_dict(request["scheme"]) if request.get("scheme") is not None else None)
    loop = asyncio.get_running_loop()
    business: asyncio.Task | None = None

    def stop() -> None:
        context.stop_requested.set()

    def watch_parent() -> None:
        try:
            while True:
                message = receive_blocking(connection)
                if message.get("type") != "stop":
                    raise ValueError("Invalid worker command")
                loop.call_soon_threadsafe(stop)
        except BaseException:
            # EOF is loss of custody. This is a dedicated worker/session, not a host.
            if sys.platform != "win32":
                os.killpg(os.getpgrp(), signal.SIGKILL)
            os._exit(137)

    threading.Thread(target=watch_parent, name="artifact-parent-watch", daemon=True).start()
    if sys.platform != "win32":
        for signum in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(signum, stop)
    try:
        sys.argv = [f"{artifact.name}:{request['entry']}"]
        with bind_context(**identity):
            function = load_entry(artifact, request["entry"])
            connection.sendall(encode({"type": "running"}))
            business = asyncio.create_task(invoke(function, context))
        code, error = await business
        connection.sendall(encode({"type": "result", "exit_code": code, "error": error}))
        return code
    except BaseException as exc:
        context.logger.exception("Artifact worker failed")
        connection.sendall(encode({
            "type": "error", "error": "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-32768:],
        }))
        return 1


def main() -> None:
    code = 1
    try:
        port, token = int(sys.argv[1]), sys.argv[2]
        connection = socket.create_connection(("127.0.0.1", port), timeout=20)
        connection.settimeout(None)
        connection.sendall(encode({
            "type": "hello", "token": token, "version": VERSION, "pid": os.getpid(),
            "python": list(sys.version_info[:3]), "sdk_root": str(Path(__file__).resolve().parents[3]),
        }))
        request = receive_blocking(connection)
        if request.get("type") != "execute":
            raise ValueError("Expected execute command")
        code = asyncio.run(execute(connection, request))
    except BaseException:
        traceback.print_exc()
    finally:
        logging.shutdown()
        sys.stdout.flush()
        sys.stderr.flush()
    # A completed artifact cannot keep its worker alive with stray user threads/tasks.
    os._exit(code)
