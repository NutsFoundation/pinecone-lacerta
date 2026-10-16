import os
from pathlib import Path
import subprocess
import sys
import textwrap

import odin
import pytest


def run_isolated(code: str, *, extra_paths: tuple[Path, ...] = ()) -> None:
    package_root = Path(odin.__file__).resolve().parent.parent
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (*extra_paths, package_root))))
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)], env=environment,
        capture_output=True, text=True, encoding="utf-8", timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_protocol_source_root_does_not_shadow_grpc() -> None:
    protocol_root = Path(odin.__file__).resolve().parent / "protocol"
    run_isolated("""
        from importlib.metadata import distribution
        from pathlib import Path

        import grpc

        expected = distribution("grpcio").locate_file("grpc/__init__.py").resolve()
        assert Path(grpc.__file__).resolve() == expected, grpc.__file__
        from grpc import aio
        from heist.manhattan.processor import ManhattanProcessor

        assert callable(aio.insecure_channel)
        assert callable(ManhattanProcessor.from_config_file)
    """, extra_paths=(protocol_root,))


@pytest.mark.parametrize("module", [
    "odin.proc.config", "odin.proc.client", "odin.slave.client",
    "odin.slave.legionary", "heist.manhattan.processor",
])
def test_import_without_parent_aio_attribute(module: str) -> None:
    run_isolated(f"""
        import importlib
        import grpc
        import grpc.aio

        # Model an import environment that loaded the submodule without exposing it on grpc.
        del grpc.aio
        importlib.import_module({module!r})
    """)


def test_async_transport_without_parent_aio_attribute() -> None:
    run_isolated("""
        import asyncio
        import grpc
        from grpc import aio

        del grpc.aio
        from odin.proc.client import GrpcRemoteProcessManagerClient
        from odin.proc.config import GrpcControlConfig
        from odin.slave.client import GrpcProcessorLifecycleClient
        from odin.slave.legionary import RavenCollectiveTaskLegionary

        async def check():
            for insecure in (True, False):
                config = GrpcControlConfig(
                    host="127.0.0.1", port=1, client_id=1,
                    client_guid="019e62b9-62c0-7e08-a9a7-f2df92900001",
                    client_path="/tests/import", insecure=insecure,
                )
                async with config.open_channel() as channel:
                    assert isinstance(channel, aio.Channel)
                    GrpcProcessorLifecycleClient(channel)
                client = GrpcRemoteProcessManagerClient(config)
                try:
                    client._validate_frame(aio.EOF)
                except ConnectionError:
                    pass
                else:
                    raise AssertionError("EOF must close the control stream")
            error = aio.AioRpcError(grpc.StatusCode.UNAVAILABLE, aio.Metadata(), aio.Metadata())
            assert RavenCollectiveTaskLegionary._is_transient(error)

        asyncio.run(check())
    """)
