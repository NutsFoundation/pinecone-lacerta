import asyncio
from collections.abc import Mapping
import logging
import math
import random

import grpc
from grpc import aio

from odin.proc.client import GrpcRemoteProcessManagerClient
from odin.slave.client import (
    GrpcProcessorLifecycleClient,
    ProcessorRegistration,
    ProcessorRegistrationError,
)


class RavenCollectiveTaskLegionary:
    """One supervised control session and one registration attempt loop at a time."""

    def __init__(
        self, node_name: str, control: GrpcRemoteProcessManagerClient,
        metadata: Mapping[str, str], *, join_timeout_seconds: float = 10,
        logger: logging.Logger | None = None,
    ) -> None:
        if not node_name.strip() or node_name != node_name.strip():
            raise ValueError("Processor node_name must be a nonblank unpadded name")
        if not math.isfinite(join_timeout_seconds) or join_timeout_seconds <= 0:
            raise ValueError("join_timeout_seconds must be finite and positive")
        self.node_name = node_name
        self.control = control
        self._metadata = dict(metadata)
        self._join_timeout_seconds = join_timeout_seconds
        self._logger = logger or logging.getLogger(__name__)
        self._registered = asyncio.Event()
        self._runner: asyncio.Task[None] | None = None
        self._stop_task: asyncio.Task[None] | None = None
        self._registration: ProcessorRegistration | None = None
        self._last_error: BaseException | None = None

    @property
    def registration(self) -> ProcessorRegistration | None:
        return self._registration

    @property
    def started(self) -> bool:
        return self._runner is not None

    async def wait_stopped(self) -> None:
        runner = self._runner
        if runner is not None:
            await asyncio.wait((runner,))
            if not runner.cancelled():
                runner.result()

    @property
    def last_error(self) -> BaseException | None:
        return self._last_error

    async def start(self, *, timeout: float = 30) -> ProcessorRegistration:
        if self._runner is not None:
            raise RuntimeError("Processor already started; call stop() before starting again")
        self._last_error = None
        self._stop_task = None
        self._runner = asyncio.create_task(self._run(), name=f"odin-processor:{self.node_name}")
        self._runner.add_done_callback(self._finished)
        succeeded = False
        try:
            registration = await self.wait_registered(timeout=timeout)
            succeeded = True
            return registration
        finally:
            if not succeeded:
                await self.stop()

    async def stop(self) -> None:
        runner = self._runner
        if runner is None:
            return
        if self._stop_task is None:
            self._stop_task = asyncio.create_task(self._stop_runner(runner))
        await asyncio.shield(self._stop_task)

    async def _stop_runner(self, runner: asyncio.Task[None]) -> None:
        runner.cancel()
        await asyncio.gather(runner, return_exceptions=True)
        if self._runner is runner:
            self._runner = None
        self._clear_registration()

    async def wait_registered(self, *, timeout: float = 30) -> ProcessorRegistration:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Registration timeout must be finite and positive")
        runner = self._runner
        if runner is None:
            raise RuntimeError("Processor has not been started")
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            waiter = asyncio.create_task(self._registered.wait())
            try:
                done, _ = await asyncio.wait(
                    (runner, waiter), timeout=max(0, deadline - loop.time()),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if runner in done:
                    if runner.cancelled():
                        raise ConnectionError(f"Processor {self.node_name} stopped before registration")
                    runner.result()
                    raise ConnectionError(f"Processor {self.node_name} stopped before registration")
                if waiter not in done:
                    raise TimeoutError(f"Processor {self.node_name} did not register within {timeout} seconds")
                if self._registration is not None:
                    return self._registration
            finally:
                waiter.cancel()
                await asyncio.gather(waiter, return_exceptions=True)

    def _finished(self, runner: asyncio.Task[None]) -> None:
        if not runner.cancelled():
            self._last_error = runner.exception()
            if self._last_error is not None:
                self._logger.error(
                    "Processor %s stopped: %s", self.node_name, self._last_error,
                    exc_info=(type(self._last_error), self._last_error, self._last_error.__traceback__),
                )

    def _clear_registration(self) -> None:
        self._registration = None
        self._registered.clear()

    async def _run(self) -> None:
        config = self.control.config
        delay = config.reconnect_initial_seconds
        try:
            async with config.open_channel() as channel:
                while True:
                    try:
                        await self._run_session(channel)
                    except (aio.AioRpcError, ConnectionError, TimeoutError, asyncio.TimeoutError) as exc:
                        if not config.auto_reconnect or not self._is_transient(exc):
                            raise
                        self._last_error = exc
                        self._logger.warning("Processor %s reconnecting after: %s", self.node_name, exc)
                    await asyncio.sleep(random.uniform(delay * 0.8, delay))
                    delay = min(delay * 2, config.reconnect_max_seconds)
        finally:
            self._clear_registration()

    async def _run_session(self, channel: aio.Channel) -> None:
        ready: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        control_task = asyncio.create_task(self.control.run(channel, ready))
        join_task = asyncio.create_task(self._register(ready, GrpcProcessorLifecycleClient(channel)))
        try:
            done, _ = await asyncio.wait((control_task, join_task), return_when=asyncio.FIRST_COMPLETED)
            if control_task in done:
                control_task.result()
                raise ConnectionError("Odin control session ended")
            join_task.result()
            await control_task
        finally:
            self._clear_registration()
            control_task.cancel()
            join_task.cancel()
            ready.cancel()
            await asyncio.gather(control_task, join_task, return_exceptions=True)

    async def _register(
        self, ready: asyncio.Future[str], lifecycle: GrpcProcessorLifecycleClient,
    ) -> None:
        session_guid = await ready
        config = self.control.config
        delay = config.reconnect_initial_seconds
        while True:
            try:
                self._registration = await lifecycle.join_regiment(
                    self.node_name, config.client_id, self._metadata,
                    timeout=self._join_timeout_seconds,
                )
                self._last_error = None
                self._registered.set()
                self._logger.info("Processor %s registered in control session %s", self.node_name, session_guid)
                return
            except (ProcessorRegistrationError, aio.AioRpcError) as exc:
                if isinstance(exc, aio.AioRpcError) and not self._is_transient(exc):
                    raise
                self._last_error = exc
                self._logger.warning("Processor %s registration retry: %s", self.node_name, exc)
            await asyncio.sleep(random.uniform(delay * 0.8, delay))
            delay = min(delay * 2, config.reconnect_max_seconds)

    @staticmethod
    def _is_transient(error: BaseException) -> bool:
        if isinstance(error, aio.AioRpcError):
            # A stream closed during a write can also surface as INTERNAL in gRPC Core.
            return error.code() in (
                grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED,
                grpc.StatusCode.INTERNAL,
            )
        return isinstance(error, (ConnectionError, TimeoutError, asyncio.TimeoutError))
