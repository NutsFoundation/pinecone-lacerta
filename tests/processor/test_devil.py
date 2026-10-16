import asyncio
from copy import deepcopy
from types import SimpleNamespace

import pytest

from tests.processor.devil.harness import ShadowHarness, read_config
from tests.processor.devil.probe import offline, online, ShadowProbe, wait_until
from tests.processor.devil.proxy import DisconnectProxy


def test_proxy_really_disconnects_both_ends_and_rejects_while_closed():
    async def run():
        peers = set()
        closed = asyncio.Event()
        async def echo(reader, writer):
            peers.add(writer)
            try:
                while data := await reader.read(1024):
                    writer.write(data)
                    await writer.drain()
            except (ConnectionError, OSError):
                pass
            finally:
                writer.close()
                peers.discard(writer)
                closed.set()
        server = await asyncio.start_server(echo, "127.0.0.1", 0)
        proxy = DisconnectProxy("127.0.0.1", server.sockets[0].getsockname()[1])
        await proxy.start()
        try:
            for _ in range(3):
                proxy.restore()
                closed.clear()
                reader, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
                writer.write(b"unaltered grpc bytes")
                await writer.drain()
                assert await asyncio.wait_for(reader.readexactly(20), 2) == b"unaltered grpc bytes"
                await proxy.disconnect()
                await asyncio.wait_for(closed.wait(), 2)
                assert not peers and proxy.active_connections == 0
                try:
                    assert await asyncio.wait_for(reader.read(), 2) == b""
                except ConnectionResetError:
                    pass
                writer.close()
                blocked, blocked_writer = await asyncio.open_connection("127.0.0.1", proxy.port)
                try:
                    assert await asyncio.wait_for(blocked.read(), 2) == b""
                except ConnectionResetError:
                    pass
                blocked_writer.close()
            assert proxy.accepted == 3 and proxy.rejected == 3
            assert not proxy.errors
        finally:
            await proxy.close()
            server.close()
            await server.wait_closed()
    asyncio.run(run())


def test_online_requires_unique_active_session_and_correct_identity():
    snapshot = {"processor": {"rpcReadyStatus": "Running", "transport": "Grpc", "controlClientId": "123",
                              "sessionCount": 1}, "connections": [{"active": True}]}
    assert online(snapshot, 123)
    assert not online(snapshot, 456)
    duplicate = deepcopy(snapshot)
    duplicate["connections"].append({"active": True})
    assert not online(duplicate, 123)
    assert not offline(snapshot)
    snapshot["processor"].update(rpcReadyStatus="Offline", sessionCount=0)
    assert not offline(snapshot)
    snapshot["connections"] = []
    assert offline(snapshot)


def test_wait_has_deadline_and_does_not_swallow_probe_errors():
    async def run():
        async def pending():
            return {"online": False}
        with pytest.raises(TimeoutError, match="never online"):
            await wait_until("never online", pending, lambda value: value["online"], timeout=0.01, check=lambda: None)
        async def broken():
            raise ValueError("invalid response")
        with pytest.raises(ValueError, match="invalid response"):
            await wait_until("invalid", broken, bool, timeout=1, check=lambda: None)
    asyncio.run(run())


def test_api_rejects_successful_http_with_failed_business_response(monkeypatch):
    class Response:
        status = 200
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read(self):
            return b'{"code":500,"success":false,"data":{}}'
    monkeypatch.setattr("tests.processor.devil.probe.build_opener",
                        lambda *args: SimpleNamespace(open=lambda *args, **kwargs: Response()))
    with pytest.raises(AssertionError, match="Unsuccessful API"):
        ShadowProbe("http://127.0.0.1")._request("/probe", None, None, "GET")


def test_server_heartbeat_evidence_is_scoped_and_reads_incrementally(tmp_path):
    # Construct without invoking any Java, file packaging, or network operation.
    harness = object.__new__(ShadowHarness)
    from collections import Counter
    harness.heartbeats = Counter()
    harness._log_position = 0
    harness._partial = ""
    harness.log_path = tmp_path / "shadow.log"
    harness.log_path.write_text("[GrpcControl] [Heartbeat] (ClientId: `12`, Session: `abc`)\n", encoding="utf-8")
    assert harness.heartbeat_count(12, "abc") == 1
    assert harness.heartbeat_count(12, "abc") == 1
    assert harness.heartbeat_count(13, "abc") == 0
    assert harness.heartbeat_count(12, "old") == 0
    with harness.log_path.open("a", encoding="utf-8") as log:
        log.write("[GrpcControl] [Heartbeat] (ClientId: `12`, Session: `abc`)\n")
    assert harness.heartbeat_count(12, "abc") == 2


def test_config_loader_does_not_allow_duplicate_keys(tmp_path):
    path = tmp_path / "invalid.json5"
    path.write_text('{"enable":true,"enable":false}', encoding="utf-8")
    with pytest.raises(ValueError):
        read_config(path)
