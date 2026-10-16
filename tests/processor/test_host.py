import asyncio
import json
import logging

import pytest

from heist.manhattan.processor import ManhattanProcessor
from odin.proc.config import GrpcControlConfig
from odin.proc.errors import ProcessorRejectedError
from odin.proc.processor import Processor
from odin.proc.settings import TracerConfig
from odin.protocol.generated import remote_process_lifecycle_pb2 as wire
from tests.odin.grpc_peer import OdinPeer, eventually


def control_config(port: int) -> GrpcControlConfig:
    return GrpcControlConfig(
        host="127.0.0.1", port=port, client_id=61001,
        client_guid="019e62b9-62c0-7e08-a9a7-f2df92900001", client_path="/tests/host",
        insecure=True, heartbeat_interval_seconds=0.02, reconnect_initial_seconds=0.01,
    )


def test_file_host_reconnect_reuses_identity_and_allocators(config_file, document, allocators) -> None:
    async def run():
        peer = OdinPeer()
        document["System"]["Odin"]["GrpcControl"].update(port=await peer.start(), reconnectInitialMillis=10, heartbeatIntervalMillis=20)
        config_file.write_text(json.dumps(document), encoding="utf-8")
        guids, numeric_ids = allocators
        processor = ManhattanProcessor.from_config_file(config_file, guid_allocator=guids, guid_allocator64=numeric_ids)
        try:
            await processor.start(timeout=2)
            assert isinstance(processor, Processor)
            await peer.streams[0].put(None)
            await eventually(lambda: len(peer.joins) == 2)
            await processor.wait_registered(timeout=2)
            assert peer.musters[0].client_muster == peer.musters[1].client_muster
            numeric_ids.next_guid_i64.assert_called_once()
            assert processor.guid_allocator is guids
            assert processor.registration.guid != processor.control_config.client_guid
        finally:
            await processor.stop()
            await peer.stop()
    asyncio.run(run())


@pytest.mark.parametrize("finish", ["shutdown", "stop", "duration", "cancel", "fatal"])
def test_serve_termination_cleans_up(finish) -> None:
    async def run():
        peer = OdinPeer()
        processor = Processor("python-test", control_config(await peer.start()))
        shutdown = asyncio.Event()
        task = asyncio.create_task(processor.serve(shutdown=shutdown, startup_timeout=2, duration=0.1 if finish == "duration" else None))
        try:
            await eventually(lambda: processor.registration is not None)
            if finish == "shutdown":
                shutdown.set()
            elif finish == "stop":
                await processor.stop()
            elif finish == "cancel":
                task.cancel()
            elif finish == "fatal":
                await peer.streams[0].put(wire.RemoteProcessControlFrame(
                    client_id=61001, frame_type=wire.APOPTOSIS, error=wire.ErrorFrame(message="test shutdown"),
                ))
            if finish == "fatal":
                with pytest.raises(ProcessorRejectedError):
                    await asyncio.wait_for(task, 2)
            elif finish == "cancel":
                with pytest.raises(asyncio.CancelledError):
                    await task
            else:
                await asyncio.wait_for(task, 2)
            await eventually(lambda: peer.active_streams == 0)
            assert processor.registration is None
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await processor.stop()
            await peer.stop()
    asyncio.run(run())


def test_owned_log_handlers_released_on_failure_restart_and_stop(tmp_path) -> None:
    async def run():
        peer = OdinPeer()
        processor = Processor(
            "python-test", control_config(await peer.start()),
            tracer=TracerConfig(False, tmp_path / "logs/info.log", tmp_path / "logs/error.log"),
        )
        root_handlers = tuple(logging.getLogger().handlers)
        try:
            peer.join_errors = ["[!Apoptosis] test rejection"]
            with pytest.raises(ProcessorRejectedError):
                await processor.start(timeout=2)
            assert not processor.logger.handlers
            assert "test rejection" in (tmp_path / "logs/error.log").read_text(encoding="utf-8")
            await processor.start(timeout=2)
            assert len(processor.logger.handlers) == 2
            with pytest.raises(RuntimeError, match="already started"):
                await processor.start(timeout=2)
            assert len(processor.logger.handlers) == 2
            await processor.stop()
            assert not processor.logger.handlers
            assert tuple(logging.getLogger().handlers) == root_handlers
        finally:
            await processor.stop()
            await peer.stop()
    asyncio.run(run())


def test_injected_logger_is_not_reconfigured(tmp_path) -> None:
    logger = logging.Logger("external")
    handler = logging.NullHandler()
    logger.addHandler(handler)
    processor = Processor("python-test", control_config(5888), logger=logger, tracer=TracerConfig(info_path=tmp_path / "unused.log"))
    asyncio.run(processor.stop())
    assert processor.logger is logger
    assert logger.handlers == [handler]
    assert not (tmp_path / "unused.log").exists()


def test_no_nested_event_loop() -> None:
    async def run():
        processor = Processor("python-test", control_config(5888))
        with pytest.raises(RuntimeError, match="use await serve"):
            processor.run_forever()
    asyncio.run(run())


def test_concurrent_serve_rejected_without_stopping_owner() -> None:
    async def run():
        peer = OdinPeer()
        processor = Processor("python-test", control_config(await peer.start()))
        owner = asyncio.create_task(processor.serve())
        duplicate = asyncio.create_task(processor.serve())
        try:
            with pytest.raises(RuntimeError, match="already started"):
                await duplicate
            await eventually(lambda: processor.registration is not None)
            assert not owner.done()
            assert len(peer.joins) == 1
        finally:
            await processor.stop()
            await asyncio.wait_for(owner, 2)
            await peer.stop()
    asyncio.run(run())


@pytest.mark.parametrize("finish", ["stop", "shutdown"])
def test_stop_while_handshake_is_pending(finish) -> None:
    async def run():
        peer = OdinPeer()
        peer.ready_delay = 60
        processor = Processor("python-test", control_config(await peer.start()))
        shutdown = asyncio.Event()
        serving = asyncio.create_task(processor.serve(shutdown=shutdown))
        try:
            await eventually(lambda: bool(peer.musters))
            if finish == "stop":
                await asyncio.gather(processor.stop(), processor.stop())
            else:
                shutdown.set()
            await asyncio.wait_for(serving, 2)
            await eventually(lambda: peer.active_streams == 0)
        finally:
            serving.cancel()
            await asyncio.gather(serving, return_exceptions=True)
            await processor.stop()
            await peer.stop()
    asyncio.run(run())
