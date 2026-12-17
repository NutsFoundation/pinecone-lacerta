import asyncio
from dataclasses import replace
from pathlib import Path
import sys

import pytest

from heist.artifact import ArtifactRuntime, ExecutionMode, ExecutionState, TerminationReason


def test_subprocess_closes_client_before_waiting_for_server(runtime, wheel_factory, monkeypatch):
    """Server.wait_closed includes accepted clients on modern Linux asyncio."""
    original = asyncio.start_server
    writers = []

    async def start_server(callback, *args, **kwargs):
        def connected(reader, writer):
            writers.append(writer)
            callback(reader, writer)

        server = await original(connected, *args, **kwargs)

        class CheckedServer:
            sockets = server.sockets

            def close(self):
                server.close()

            async def wait_closed(self):
                assert writers and all(writer.is_closing() for writer in writers)
                await server.wait_closed()

        return CheckedServer()

    monkeypatch.setattr(asyncio, "start_server", start_server)
    ref = wheel_factory('async def main(context):\n    return 0\n')

    async def check():
        async with runtime:
            execution = await runtime.start(await runtime.prepare(ref), mode=ExecutionMode.Subprocess)
            result = await asyncio.wait_for(execution.wait(), 10)
            assert result.reason == TerminationReason.Completed, result

    asyncio.run(check())


@pytest.mark.skipif(sys.platform != "linux", reason="Linux process-group acceptance")
@pytest.mark.parametrize("finish", ["normal", "cancel", "timeout"])
def test_linux_reaps_artifact_descendants(runtime, wheel_factory, finish):
    ref = wheel_factory('''import asyncio
from pathlib import Path
import subprocess
import sys
async def main(context):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    Path(context.arguments["pid_file"]).write_text(str(child.pid))
    if context.arguments["finish"] == "normal":
        return 0
    if context.arguments["finish"] == "cancel":
        await context.stop_requested.wait()
    else:
        await asyncio.sleep(120)
''')

    async def check():
        async with runtime:
            pid_file = runtime.config.work_root.parent / "child.pid"
            execution = await runtime.start(await runtime.prepare(ref), mode=ExecutionMode.Subprocess,
                arguments={"pid_file": str(pid_file), "finish": finish},
                timeout_seconds=2 if finish == "timeout" else None)
            for _ in range(200):
                if pid_file.exists():
                    break
                await asyncio.sleep(0.01)
            assert pid_file.exists()
            pid = int(pid_file.read_text())
            if finish == "cancel":
                await execution.stop(grace_seconds=1)
            result = await asyncio.wait_for(execution.wait(), 10)
            assert result.reason == {"normal": TerminationReason.Completed,
                "cancel": TerminationReason.Cancelled, "timeout": TerminationReason.TimedOut}[finish]
            for _ in range(200):
                status = Path(f"/proc/{pid}/stat")
                if not status.exists() or status.read_text().split(") ", 1)[1].startswith("Z "):
                    break
                await asyncio.sleep(0.01)
            else:
                raise AssertionError(f"Artifact child {pid} is still running")

    asyncio.run(check())


def test_stubborn_inprocess_stop_is_not_false_success(runtime, wheel_factory):
    ref = wheel_factory('''import asyncio
async def main(context):
    while not context.services.is_set():
        try:
            await asyncio.sleep(0.01)
        except asyncio.CancelledError:
            pass
''')
    async def check():
        release = asyncio.Event()
        execution = await runtime.start(await runtime.prepare(ref), mode=ExecutionMode.InProcess, services=release)
        await execution.wait_started()
        await asyncio.sleep(0)
        try:
            with pytest.raises(TimeoutError, match="remains owned"):
                await execution.stop(grace_seconds=0.02)
            assert execution.state == ExecutionState.Stopping
            assert execution.result is None
        finally:
            release.set()
            await execution.wait()
            await runtime.close()
    asyncio.run(check())


def test_queued_execution_can_be_stopped_without_starting(runtime, wheel_factory):
    ref = wheel_factory('async def main(context):\n    await context.stop_requested.wait()\n')
    async def check():
        single = ArtifactRuntime(replace(runtime.config, max_concurrency=1, max_records=2))
        async with single:
            artifact = await single.prepare(ref)
            first = await single.start(artifact, mode=ExecutionMode.InProcess)
            await first.wait_started()
            second = await single.start(artifact, mode=ExecutionMode.InProcess)
            result = await second.stop(grace_seconds=0.1)
            assert not result.start_time_millis
            assert result.reason == TerminationReason.Cancelled
            single.forget(second.guid)
            third = await single.start(artifact, mode=ExecutionMode.InProcess)
            with pytest.raises(RuntimeError, match="record limit"):
                await single.start(artifact, mode=ExecutionMode.InProcess)
            await first.stop()
            await asyncio.wait_for(third.wait_started(), 1)
            await third.stop()
    asyncio.run(check())


@pytest.mark.parametrize("body,expected", [
    ('def main(context):\n    return 0\n', TerminationReason.InitFailure),
    ('raise RuntimeError("import-failure")\nasync def main(context):\n    pass\n', TerminationReason.InitFailure),
    ('import os\nasync def main(context):\n    os._exit(9)\n', TerminationReason.Failed),
])
def test_worker_start_and_runtime_failures(runtime, wheel_factory, body, expected):
    ref = wheel_factory(body)
    async def check():
        async with runtime:
            execution = await runtime.start(await runtime.prepare(ref), mode=ExecutionMode.Subprocess)
            result = await asyncio.wait_for(execution.wait(), 10)
            assert result.reason == expected, result
            if expected == TerminationReason.Failed:
                assert result.exit_code == 9
    asyncio.run(check())


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Job Object acceptance test")
@pytest.mark.parametrize("natural_exit", [False, True])
def test_windows_reaps_worker_descendants(runtime, wheel_factory, natural_exit):
    import win32api
    import win32con
    import win32event
    ref = wheel_factory('''import asyncio
from pathlib import Path
import subprocess
import sys
async def main(context):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], close_fds=True)
    Path(context.arguments["pid_file"]).write_text(str(child.pid))
    await context.stop_requested.wait()
''')
    async def check():
        async with runtime:
            pid_file = runtime.config.work_root.parent / "child.pid"
            execution = await runtime.start(
                await runtime.prepare(ref), mode=ExecutionMode.Subprocess, arguments={"pid_file": str(pid_file)},
            )
            await execution.wait_started()
            for _ in range(200):
                if pid_file.exists():
                    break
                await asyncio.sleep(0.01)
            child_pid = int(pid_file.read_text())
            process = win32api.OpenProcess(win32con.SYNCHRONIZE, False, child_pid)
            try:
                if natural_exit:
                    await execution.stop(grace_seconds=1)
                else:
                    await execution.kill()
                assert win32event.WaitForSingleObject(process, 2000) == win32event.WAIT_OBJECT_0
            finally:
                process.Close()
    asyncio.run(check())
