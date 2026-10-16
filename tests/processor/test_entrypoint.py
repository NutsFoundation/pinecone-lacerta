import asyncio
import signal
from unittest.mock import patch

import pytest

from heist.manhattan.processor import ManhattanProcessor
from odin.proc.entrypoint import run_processor


def test_cli_calls_sdk_with_explicit_config(config_file) -> None:
    with patch.object(ManhattanProcessor, "from_config_file") as factory:
        assert run_processor(ManhattanProcessor, ["--config", str(config_file), "--startup-timeout", "5", "--duration", "1"]) == 0
    factory.assert_called_once_with(config_file)
    factory.return_value.run_forever.assert_called_once_with(startup_timeout=5, duration=1)


def test_cli_requires_config_and_reports_failure(caplog) -> None:
    with pytest.raises(SystemExit) as error:
        run_processor(ManhattanProcessor, [])
    assert error.value.code == 2
    assert run_processor(ManhattanProcessor, ["--config", "absent-processor-config.json5"]) == 1
    assert "Invalid processor configuration" in caplog.text


def test_signals_stop_service_and_restore_handlers(config_file) -> None:
    processor = ManhattanProcessor.from_config_file(config_file)
    previous = signal.getsignal(signal.SIGINT)
    stopped = []

    async def serve(*, shutdown, startup_timeout, duration):
        asyncio.get_running_loop().call_soon(signal.raise_signal, signal.SIGINT)
        try:
            await shutdown.wait()
        finally:
            stopped.append(True)

    with patch.object(processor, "serve", side_effect=serve):
        processor.run_forever(startup_timeout=2)
    assert stopped == [True]
    assert signal.getsignal(signal.SIGINT) is previous


def test_run_forever_propagates_background_failure(config_file) -> None:
    processor = ManhattanProcessor.from_config_file(config_file)
    previous = signal.getsignal(signal.SIGINT)

    async def serve(**kwargs):
        raise RuntimeError("test background failure")

    with patch.object(processor, "serve", side_effect=serve):
        with pytest.raises(RuntimeError, match="test background failure"):
            processor.run_forever()
    assert signal.getsignal(signal.SIGINT) is previous
