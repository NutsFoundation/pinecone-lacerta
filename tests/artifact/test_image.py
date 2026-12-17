import asyncio
from dataclasses import replace
import json
from uuid import uuid4

import pytest

from heist.manhattan.processor import ManhattanProcessor
from heist.manhattan.processor.artifact_image import PythonArtifactImage
from odin.proc.config import GrpcControlConfig
from odin.proc.image import ProcessCommand, ProcessImageManager
from odin.proc.image.control import ProcessImageControl
from odin.protocol.generated import remote_process_lifecycle_pb2 as wire
from tests.odin.grpc_peer import OdinPeer, eventually


def command(ref, **kwargs):
    return ProcessCommand("", "artifact-test", ref.source, (
        f"--artifact.sha256={ref.sha256}", "--artifact.entry=main",
    ), **kwargs)


def test_reconnect_reports_natural_completion_without_another_command(runtime, wheel_factory, tmp_path):
    ref = wheel_factory('''import asyncio
from pathlib import Path
async def main(context):
    Path(context.arguments['started']).write_text('ready')
    while not Path(context.arguments['release']).exists():
        await asyncio.sleep(0.01)
    return 0
''')

    async def check():
        peer = OdinPeer()
        port = await peer.start()
        config = GrpcControlConfig('127.0.0.1', port, 124, str(uuid4()), '/tests/reconnect-natural',
            insecure=True, heartbeat_interval_seconds=0.03,
            reconnect_initial_seconds=0.02, reconnect_max_seconds=0.05)
        processor = ManhattanProcessor('natural-completion-test', config, images=(PythonArtifactImage(runtime),))
        started, release = tmp_path / 'started', tmp_path / 'release'
        try:
            await processor.start(timeout=3)
            frame = wire.RemoteProcessControlFrame(
                frame_guid=str(uuid4()), client_id=config.client_id, frame_type=wire.VITALIZE_REMOTE_PROCESS,
                uprocess_mirror=wire.UProcessMirror(process_name='natural-completion', image_path=ref.source,
                    arguments=(*command(ref).arguments, '--artifact.arguments=' + json.dumps({
                        'started': str(started), 'release': str(release)}))))
            await peer.streams[-1].put(frame)
            await eventually(lambda: any(f.correlation_guid == frame.frame_guid for f in peer.frames), timeout=10)
            reply = next(f for f in peer.frames if f.correlation_guid == frame.frame_guid)
            assert reply.command_result.success, reply
            pid = reply.command_result.process_runtime_meta.pid
            await eventually(started.exists, timeout=10)
            await peer.streams[-1].put(None)
            await eventually(lambda: len(peer.joins) == 2, timeout=5)
            # Do not send QUERY/START/SIGNAL: those re-arm monitoring and can
            # hide loss of ownership when the old transport waiter is cancelled.
            release.write_text('finish')
            await eventually(lambda: any(f.frame_type == wire.PROCESS_TERMINATED
                and f.process_runtime_meta.pid == pid for f in peer.frames), timeout=10)
            terminal = next(f for f in peer.frames if f.frame_type == wire.PROCESS_TERMINATED
                            and f.process_runtime_meta.pid == pid)
            assert terminal.process_runtime_meta.termination_status == 'Expected'
            assert processor.image_manager.journal.get(pid)['snapshot'] is not None
        finally:
            release.write_text('finish')
            await processor.stop()
            await runtime.close()
            await peer.stop()

    asyncio.run(check())


def test_image_create_start_idempotency_query_and_rejection(runtime, wheel_factory):
    ref = wheel_factory('async def main(context):\n    await context.stop_requested.wait()\n')
    async def check():
        manager = ProcessImageManager((PythonArtifactImage(runtime),))
        try:
            request = str(uuid4())
            first, second = await asyncio.gather(manager.create(command(ref), request), manager.create(command(ref), request))
            assert first is second
            assert first.snapshot().status == "Created"
            assert manager.contains(first.pid)
            assert not manager.contains(str(uuid4()))
            with pytest.raises(ValueError, match="different process"):
                await manager.create(replace(command(ref), pid=first.pid, name="conflict"), str(uuid4()))
            await asyncio.gather(first.start(), first.start())
            assert first.snapshot().status == "Activated"
            result = await first.signal("SIGTERM", 1)
            assert result.termination_status == "SignalApoptosis"
            await first.start()
            assert first.snapshot() == result
            manager.forget(first.pid)
            assert not manager.contains(first.pid)
            with pytest.raises(ValueError, match="Unsupported"):
                await manager.create(replace(command(ref), arguments=command(ref).arguments + ("--artifact.mode=InProcess",)), str(uuid4()))
            with pytest.raises(ValueError, match="overrides"):
                await manager.create(command(ref, environment=(("PYTHONPATH", "bad"),)), str(uuid4()))
        finally:
            await manager.close()
            await runtime.close()
    asyncio.run(check())


def test_image_accepts_idempotent_system_startup_arguments(runtime, wheel_factory):
    ref = wheel_factory('async def main(context):\n    return 0\n')

    async def check():
        image = PythonArtifactImage(runtime)
        duplicate = replace(
            command(ref),
            arguments=command(ref).arguments + (
                "--insRootGuid=root-guid",
                "--insRootGuid=root-guid",
            ),
        )
        process = await image.create(replace(duplicate, pid=str(uuid4())))
        assert process.reference == ref
        with pytest.raises(ValueError, match="Conflicting duplicate"):
            await image.create(replace(
                command(ref),
                pid=str(uuid4()),
                arguments=command(ref).arguments + (
                    "--insRootGuid=root-guid",
                    "--insRootGuid=other-root-guid",
                ),
            ))

    try:
        asyncio.run(check())
    finally:
        asyncio.run(runtime.close())


def test_stop_before_start_never_executes(runtime, wheel_factory):
    ref = wheel_factory('async def main(context):\n    raise RuntimeError("must not run")\n')
    async def check():
        async with runtime:
            image = PythonArtifactImage(runtime)
            handle = await image.create(replace(command(ref), pid=str(uuid4())))
            stopped = await handle.signal("SIGKILL", 1)
            await handle.start()
            assert await handle.wait() == stopped
            assert not runtime.config.work_root.exists()
    asyncio.run(check())


def test_control_releases_forgotten_process_monitors(runtime, wheel_factory):
    ref = wheel_factory('async def main(context):\n    raise RuntimeError("must not run")\n')
    async def check():
        manager = ProcessImageManager((PythonArtifactImage(runtime),), max_records=1)
        control = ProcessImageControl(manager)
        sent = []
        async def send(kind, correlation, payload):
            sent.append((kind, correlation, payload))
        session = control.session(send)
        try:
            for _ in range(4):
                handle = await manager.create(command(ref), str(uuid4()))
                frame = wire.RemoteProcessControlFrame(
                    frame_guid=str(uuid4()), frame_type=wire.SIGNAL_REMOTE_PROCESS,
                    process_signal=wire.ProcessSignal(pid=handle.pid, signal="SIGKILL"),
                )
                await session.submit(frame)
                await eventually(lambda: any(
                    kind == wire.PROCESS_TERMINATED and correlation == frame.frame_guid
                    for kind, correlation, _ in sent
                ))
                await asyncio.sleep(0)
                assert not control.started
                assert not session._monitors
                manager.forget(handle.pid)
            await session.submit(wire.RemoteProcessControlFrame(
                frame_guid=str(uuid4()), frame_type=wire.CONTAIN_PROCESS,
                process_id=wire.ProcessId(pid=handle.pid),
            ))
            assert not control.started
            assert not session._monitors
        finally:
            await session.close()
            await manager.close()
            await runtime.close()
    asyncio.run(check())


def test_real_grpc_commands_and_reconnect_keep_execution(runtime, wheel_factory):
    ref = wheel_factory('async def main(context):\n    await context.stop_requested.wait()\n')
    async def check():
        peer = OdinPeer()
        port = await peer.start()
        config = GrpcControlConfig(
            "127.0.0.1", port, 123, str(uuid4()), "/tests/artifact", insecure=True,
            heartbeat_interval_seconds=0.03, reconnect_initial_seconds=0.02, reconnect_max_seconds=0.05,
        )
        processor = ManhattanProcessor("python-artifact-test", config, images=(PythonArtifactImage(runtime),))
        async def send(kind, **fields):
            frame = wire.RemoteProcessControlFrame(
                frame_guid=str(uuid4()), client_id=config.client_id, frame_type=kind, **fields,
            )
            await peer.streams[-1].put(frame)
            await eventually(lambda: any(f.correlation_guid == frame.frame_guid for f in peer.frames), timeout=10)
            return next(f for f in peer.frames if f.correlation_guid == frame.frame_guid)
        try:
            await processor.start(timeout=3)
            creation = await send(wire.CREATE_REMOTE_PROCESS, uprocess_mirror=wire.UProcessMirror(
                process_name="test", image_path=ref.source, arguments=command(ref).arguments,
            ))
            assert creation.command_result.success, creation
            pid = creation.command_result.process_runtime_meta.pid
            queried = await send(wire.QUERY_PROCESS_RUNTIME_META, process_id=wire.ProcessId(pid=pid))
            assert queried.process_runtime_meta.status == "Created"
            for _ in range(2):
                started = await send(wire.START_REMOTE_PROCESS, process_id=wire.ProcessId(pid=pid))
                assert started.command_result.success
            await peer.streams[0].put(None)
            await eventually(lambda: len(peer.joins) == 2, timeout=5)
            assert processor.image_manager.contains(pid)
            queried = await send(wire.QUERY_PROCESS_RUNTIME_META, process_id=wire.ProcessId(pid=pid))
            assert queried.process_runtime_meta.status == "Activated"
            stopped = await send(wire.SIGNAL_REMOTE_PROCESS, process_signal=wire.ProcessSignal(
                pid=pid, signal="SIGTERM", grace_timeout_millis=1000,
            ))
            assert stopped.command_result.success
            await eventually(lambda: any(f.frame_type == wire.PROCESS_TERMINATED for f in peer.frames), timeout=5)
            termination = next(f for f in peer.frames if f.frame_type == wire.PROCESS_TERMINATED)
            assert termination.process_runtime_meta.pid == pid
            assert termination.process_runtime_meta.termination_status == "SignalApoptosis"
            missing = await send(wire.CONTAIN_PROCESS, process_id=wire.ProcessId(pid=str(uuid4())))
            assert not missing.command_result.success
        finally:
            await processor.stop()
            await runtime.close()
            await peer.stop()
    asyncio.run(check())
