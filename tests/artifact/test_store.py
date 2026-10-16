import asyncio
from io import BytesIO
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from functools import partial
from threading import Thread
from zipfile import ZipFile

import pytest

from heist.artifact import ArtifactRef


def test_digest_and_concurrent_preparation(runtime, wheel_factory):
    ref = wheel_factory('async def main(context):\n    return 0\n')
    async def check():
        a, b = await asyncio.gather(runtime.prepare(ref), runtime.prepare(ref))
        assert a == b
        assert a.site.is_dir()
        with pytest.raises(ValueError, match="SHA-256"):
            await runtime.prepare(ArtifactRef(ref.source, "0" * 64))
    asyncio.run(check())


@pytest.mark.parametrize("options,expected", [
    ({"requires_python": ">=99"}, "Requires-Python"),
    ({"dependencies": ("missing-pinecone-test-dependency>=99",)}, "not installed"),
])
def test_incompatible_environment_rejected(runtime, wheel_factory, options, expected):
    ref = wheel_factory('async def main(context):\n    return 0\n', **options)
    with pytest.raises(ValueError, match=expected):
        asyncio.run(runtime.prepare(ref))


@pytest.mark.parametrize("member", ["../escape.py", "evil.pth", "odin/__init__.py", "bad/native.pyd"])
def test_unsafe_wheels_rejected_before_install(runtime, wheel_factory, member):
    ref = wheel_factory('async def main(context):\n    return 0\n')
    with ZipFile(ref.source, "a") as archive:
        archive.writestr(member, "invalid")
    with pytest.raises(ValueError):
        asyncio.run(runtime.prepare(ArtifactRef.from_file(ref.source)))
    assert not (runtime.config.cache_root.parent / "escape.py").exists()


def test_http_wheel_and_corrupt_installed_cache(runtime, wheel_factory):
    ref = wheel_factory('async def main(context):\n    return 0\n')
    source = Path(ref.source)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(source.parent)))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    async def check():
        remote = ArtifactRef(f"http://127.0.0.1:{server.server_port}/{source.name}", ref.sha256)
        prepared = await runtime.prepare(remote)
        entry = prepared.site / prepared.top_levels[0] / "entry.py"
        entry.write_text("modified", encoding="utf-8")
        with pytest.raises(ValueError, match="integrity"):
            await runtime.prepare(remote)
    try:
        asyncio.run(check())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_host_object_reader_handles_uofs_artifact_address(runtime, wheel_factory):
    ref = wheel_factory('async def main(context):\n    return 0\n')

    class Reader:
        def supports(self, address):
            return address.startswith("uofs://")

        def read(self, address):
            return BytesIO(Path(ref.source).read_bytes())

    from heist.artifact import ArtifactRuntime

    async def check():
        isolated = ArtifactRuntime(runtime.config, object_readers=(Reader(),))
        try:
            prepared = await isolated.prepare(
                ArtifactRef(f"uofs:///sys/public/{Path(ref.source).name}", ref.sha256)
            )
            assert prepared.site.is_dir()
        finally:
            await isolated.close()

    asyncio.run(check())
