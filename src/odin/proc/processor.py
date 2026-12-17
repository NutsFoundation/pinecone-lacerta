import asyncio
import json
import logging
import math
from pathlib import Path
import signal
import sys
import threading
from typing import TypeVar

from odin.proc.client import GrpcRemoteProcessManagerClient
from odin.proc.config import GrpcControlConfig
from odin.proc.settings import ProcessorConfig, TracerConfig
from odin.proc.tracing import ProcessorTracer
from odin.proc.image import ProcessImage, ProcessImageManager
from odin.slave.client import ProcessorRegistration
from odin.slave.legionary import RavenCollectiveTaskLegionary
from pinecone.util.guid import DefaultGuid64Allocator, GuidAllocator, GuidAllocator64, UUIDV7GuidAllocator


P = TypeVar("P", bound="Processor")


class Processor:
    """Python Odin host with opt-in image execution; default remains registration-only."""

    EXECUTION_CAPABILITIES = ("PY_ARTIFACT", "SCRIPT")
    BUSINESS_PATH = "/infra/odin"

    def __init__(
        self, node_name: str, control_config: GrpcControlConfig, *,
        guid_allocator: GuidAllocator | None = None, guid_allocator64: GuidAllocator64 | None = None,
        join_timeout_seconds: float = 10, logger: logging.Logger | None = None,
        tracer: TracerConfig | None = None,
        images: tuple[ProcessImage, ...] = (),
        execution_capabilities: tuple[str, ...] | None = None,
        journal_path: str | Path | None = None,
    ) -> None:
        self.node_name = node_name
        self._stop_requested = asyncio.Event()
        self._serving = False
        self.control_config = control_config
        capabilities = execution_capabilities or self.EXECUTION_CAPABILITIES
        if not capabilities or any(not isinstance(item, str) or not item.strip() for item in capabilities):
            raise ValueError("execution_capabilities must contain nonblank strings")
        self.execution_capabilities = tuple(capabilities)
        self.guid_allocator = guid_allocator if guid_allocator is not None else UUIDV7GuidAllocator()
        self.guid_allocator64 = guid_allocator64 if guid_allocator64 is not None else DefaultGuid64Allocator()
        self._tracer = None
        if tracer is not None and logger is None:
            self._tracer = ProcessorTracer(f"odin.processor.{node_name}.{control_config.client_id}", tracer)
        self.logger = logger if logger is not None else self._tracer.logger if self._tracer else logging.getLogger(__name__)
        self.image_manager = ProcessImageManager(images, guid_allocator=self.guid_allocator, journal_path=journal_path) if images else None
        control = GrpcRemoteProcessManagerClient(
            control_config, guid_allocator=self.guid_allocator, logger=self.logger, image_manager=self.image_manager,
        )
        self._legionary = RavenCollectiveTaskLegionary(
            node_name, control,
            {
                "odin.processor.establishment": "Incorporated",
                "odin.processor.runtime": "python",
                "odin.processor.bizPath": self.BUSINESS_PATH,
                "odin.processor.execCaps": json.dumps(self.execution_capabilities),
            },
            join_timeout_seconds=join_timeout_seconds, logger=self.logger,
        )

    @classmethod
    def from_config_file(
        cls: type[P], path: str | Path, *, guid_allocator: GuidAllocator | None = None,
        guid_allocator64: GuidAllocator64 | None = None, logger: logging.Logger | None = None,
        images: tuple[ProcessImage, ...] = (),
    ) -> P:
        guids = guid_allocator if guid_allocator is not None else UUIDV7GuidAllocator()
        numeric_ids = guid_allocator64 if guid_allocator64 is not None else DefaultGuid64Allocator()
        config = ProcessorConfig.from_file(path, guid_allocator=guids, guid_allocator64=numeric_ids)
        return cls(
            config.node_name, config.control, guid_allocator=guids, guid_allocator64=numeric_ids,
            join_timeout_seconds=config.join_timeout_seconds, logger=logger, tracer=config.tracer,
            images=images,
        )

    @property
    def registration(self) -> ProcessorRegistration | None:
        return self._legionary.registration

    @property
    def last_error(self) -> BaseException | None:
        return self._legionary.last_error

    async def start(self, *, timeout: float = 30) -> ProcessorRegistration:
        if not self._legionary.started:
            self._stop_requested.clear()
            if self.image_manager is not None:
                self.image_manager.resume()
        if self._tracer:
            self._tracer.start()
        try:
            registration = await self._legionary.start(timeout=timeout)
        except BaseException:
            if self._tracer and not self._legionary.started:
                self._tracer.close()
            raise
        self.logger.info(
            "Registered node=%s processorGuid=%s clientId=%s clientGuid=%s images=%s",
            self.node_name, registration.guid, self.control_config.client_id, self.control_config.client_guid,
            "enabled" if self.image_manager is not None else "unavailable",
        )
        return registration

    async def stop(self) -> None:
        self._stop_requested.set()
        try:
            try:
                if self.image_manager is not None:
                    await self.image_manager.stop_all()
            finally:
                await self._legionary.stop()
            self.logger.info("Processor %s stopped", self.node_name)
        finally:
            if self._tracer:
                self._tracer.close()

    async def wait_registered(self, *, timeout: float = 30) -> ProcessorRegistration:
        return await self._legionary.wait_registered(timeout=timeout)

    async def wait_stopped(self) -> None:
        await self._legionary.wait_stopped()

    async def serve(
        self, *, shutdown: asyncio.Event | None = None, startup_timeout: float = 30,
        duration: float | None = None,
    ) -> None:
        if duration is not None and (not math.isfinite(duration) or duration <= 0):
            raise ValueError("duration must be finite and positive")
        if self._serving or self._legionary.started:
            raise RuntimeError("Processor already started; serve() must own its lifecycle")
        self._serving = True
        self._stop_requested.clear()
        startup = asyncio.create_task(self.start(timeout=startup_timeout))
        stopped = asyncio.create_task(self._stop_requested.wait())
        waiters = [startup, stopped]
        if shutdown is not None:
            waiters.append(asyncio.create_task(shutdown.wait()))
        try:
            done, _ = await asyncio.wait(waiters, return_when=asyncio.FIRST_COMPLETED)
            if stopped in done or (shutdown is not None and shutdown.is_set()):
                return
            startup.result()
            terminal = asyncio.create_task(self.wait_stopped())
            waiters.append(terminal)
            done, _ = await asyncio.wait(waiters[1:], timeout=duration, return_when=asyncio.FIRST_COMPLETED)
            if terminal in done:
                terminal.result()
        finally:
            for waiter in waiters:
                waiter.cancel()
            await asyncio.gather(*waiters, return_exceptions=True)
            try:
                await self.stop()
            finally:
                self._serving = False

    def run_forever(self, *, startup_timeout: float = 30, duration: float | None = None) -> None:
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("run_forever must run on the main thread; use serve() when embedded")
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError("run_forever cannot nest an event loop; use await serve()")
        asyncio.run(self._serve_with_signals(startup_timeout, duration))

    async def _serve_with_signals(self, startup_timeout: float, duration: float | None) -> None:
        shutdown = asyncio.Event()
        loop = asyncio.get_running_loop()
        signals = [signal.SIGINT, signal.SIGTERM]
        if sys.platform == "win32":
            signals.append(signal.SIGBREAK)
        previous = {}

        def request_shutdown(signum: int, frame: object) -> None:
            loop.call_soon_threadsafe(shutdown.set)

        try:
            for item in signals:
                previous[item] = signal.signal(item, request_shutdown)
            await self.serve(shutdown=shutdown, startup_timeout=startup_timeout, duration=duration)
        finally:
            for item, handler in previous.items():
                signal.signal(item, handler)

    async def __aenter__(self: P) -> P:
        await self.start()
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        await self.stop()
