from __future__ import annotations

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from heist.manhattan.processor.script_image import PythonScriptImage, ScriptImageConfig
from odin.proc.image import ProcessCommand


class _DefinitionHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        guid = parse_qs(urlsplit(self.path).query).get("guid", [""])[0]
        body = json.dumps({
            "success": True,
            "data": {
                "guid": guid,
                "name": "script-smoke",
                "runtime": "python",
                "entrypoint": "main.py",
                "content": "print('script image ok', flush=True)",
            },
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def test_uniform_script_image_fetches_and_runs_python_definition(tmp_path) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _DefinitionHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()

    async def run() -> None:
        config = ScriptImageConfig(
            image_address="red:///sys/public/images/odin/uniform-script",
            definition_url=f"http://127.0.0.1:{server.server_port}/definitions",
            workspace_root=tmp_path / "workspace",
            output_root=tmp_path / "output",
        )
        image = PythonScriptImage(config)
        command = ProcessCommand(
            str(uuid4()), "script-smoke", config.image_address,
            arguments=("--odin.script.guid=script-1",),
        )
        handle = await image.create(command)
        await handle.start()
        result = await handle.wait()
        assert result.status == "Terminated"
        assert result.exit_code == 0
        handle.release()
        workspace = tmp_path / "workspace"
        assert workspace.exists()
        assert not any(path.is_file() for path in workspace.rglob("*"))

    try:
        asyncio.run(run())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
