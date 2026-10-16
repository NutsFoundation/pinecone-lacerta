import asyncio
from uuid import uuid4

import pytest

from heist.artifact import ExecutionMode, ExecutionState, TerminationReason


@pytest.mark.parametrize("mode", list(ExecutionMode))
def test_real_wheel_execution_and_resources(runtime, wheel_factory, mode):
    ref = wheel_factory('''from importlib.resources import files
async def main(context):
    assert context.arguments == {"value": 7}
    assert files(__package__).joinpath("resource.txt").read_text() == "wheel resource"
    print("artifact-output", flush=True)
    return 0
''')
    async def check():
        async with runtime:
            prepared = await runtime.prepare(ref)
            execution = await runtime.start(prepared, mode=mode, arguments={"value": 7})
            result = await asyncio.wait_for(execution.wait(), 10)
            assert result.reason == TerminationReason.Completed, result.error
            assert execution.state == ExecutionState.Finished
            if mode == ExecutionMode.Subprocess:
                assert result.os_pid
                assert "artifact-output" in (runtime.config.work_root / execution.guid / "stdout.log").read_text()
            else:
                assert result.os_pid is None
    asyncio.run(check())


@pytest.mark.parametrize("mode", list(ExecutionMode))
def test_failure_and_stop(runtime, wheel_factory, mode):
    broken = wheel_factory('async def main(context):\n    raise RuntimeError("business-failure")\n')
    resident = wheel_factory('async def main(context):\n    await context.stop_requested.wait()\n')
    async def check():
        async with runtime:
            failed = await runtime.start(await runtime.prepare(broken), mode=mode)
            result = await asyncio.wait_for(failed.wait(), 10)
            assert result.reason == TerminationReason.Failed, result
            assert "business-failure" in result.error
            execution = await runtime.start(await runtime.prepare(resident), mode=mode)
            await asyncio.wait_for(execution.wait_started(), 10)
            waiter = asyncio.create_task(execution.wait())
            waiter.cancel()
            await asyncio.gather(waiter, return_exceptions=True)
            assert execution.result is None
            results = await asyncio.gather(execution.stop(grace_seconds=1), execution.stop(grace_seconds=1))
            assert results[0] == results[1]
            assert results[0].reason == TerminationReason.Cancelled
    asyncio.run(check())


def test_inprocess_host_services_and_kill_rejected(runtime, wheel_factory):
    ref = wheel_factory('async def main(context):\n    context.services.append(context.execution_guid)\n    await context.stop_requested.wait()\n')
    async def check():
        async with runtime:
            services = []
            artifact = await runtime.prepare(ref)
            with pytest.raises(ValueError, match="Host services"):
                await runtime.start(artifact, mode=ExecutionMode.Subprocess, services=services)
            execution = await runtime.start(artifact, mode=ExecutionMode.InProcess, services=services)
            await execution.wait_started()
            await asyncio.sleep(0)
            assert services == [execution.guid]
            with pytest.raises(RuntimeError, match="cannot be killed"):
                await execution.kill()
            await execution.stop()
    asyncio.run(check())


def test_timeout_and_forced_worker_exit(runtime, wheel_factory):
    ref = wheel_factory('import asyncio\nasync def main(context):\n    while True:\n        await asyncio.sleep(1)\n')
    async def check():
        async with runtime:
            artifact = await runtime.prepare(ref)
            timed = await runtime.start(artifact, mode=ExecutionMode.Subprocess, timeout_seconds=0.8)
            result = await asyncio.wait_for(timed.wait(), 10)
            assert result.reason == TerminationReason.TimedOut, result
            killed = await runtime.start(artifact, mode=ExecutionMode.Subprocess)
            await asyncio.wait_for(killed.wait_started(), 10)
            result = await killed.kill()
            assert result.reason == TerminationReason.Killed
    asyncio.run(check())


def test_versions_subprocess_isolated_inprocess_pinned(runtime, wheel_factory):
    name = "pav_" + uuid4().hex[:12]
    first = wheel_factory('async def main(context):\n    return 0\n', name=name)
    second = wheel_factory('async def main(context):\n    return 7\n', name=name, version="0.2.0")
    async def check():
        async with runtime:
            a, b = await runtime.prepare(first), await runtime.prepare(second)
            for artifact, code in ((a, 0), (b, 7)):
                execution = await runtime.start(artifact, mode=ExecutionMode.Subprocess)
                result = await execution.wait()
                assert result.exit_code == code, result
            execution = await runtime.start(a, mode=ExecutionMode.InProcess)
            assert (await execution.wait()).exit_code == 0
            execution = await runtime.start(b, mode=ExecutionMode.InProcess)
            assert (await execution.wait()).reason == TerminationReason.InitFailure
    asyncio.run(check())


def test_worker_ignores_pythonpath_and_limits_logs(runtime, wheel_factory, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "Z:/wrong-python-environment")
    ref = wheel_factory('import sys\nasync def main(context):\n    assert not any("wrong-python" in x for x in sys.path)\n    print("x" * 100000)\n')
    async def check():
        async with runtime:
            execution = await runtime.start(await runtime.prepare(ref), mode=ExecutionMode.Subprocess)
            result = await asyncio.wait_for(execution.wait(), 10)
            assert result.reason == TerminationReason.Completed, result
            assert (runtime.config.work_root / execution.guid / "stdout.log").stat().st_size == 1024
    asyncio.run(check())
