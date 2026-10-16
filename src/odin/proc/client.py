import asyncio
import logging
import socket
import time
from uuid import UUID

import grpc
from grpc import aio

from odin.proc.config import GrpcControlConfig
from odin.proc.errors import ControlProtocolError, ProcessorRejectedError
from odin.proc.image.control import ProcessImageControl
from odin.proc.image.manager import ProcessImageManager
from odin.protocol.generated import remote_process_lifecycle_pb2 as wire
from odin.protocol.generated.remote_process_lifecycle_pb2_grpc import RemoteProcessLifecycleStub
from pinecone.util.guid import GuidAllocator, UUIDV7GuidAllocator


class GrpcRemoteProcessManagerClient:
    """Odin control transport with an optional, explicitly installed image manager."""

    def __init__(
        self, config: GrpcControlConfig, *, guid_allocator: GuidAllocator | None = None,
        logger: logging.Logger | None = None,
        image_manager: ProcessImageManager | None = None,
    ) -> None:
        self.config = config
        self._guid_allocator = guid_allocator if guid_allocator is not None else UUIDV7GuidAllocator()
        self._logger = logger or logging.getLogger(__name__)
        self._images = ProcessImageControl(image_manager) if image_manager is not None else None

    def _frame(self, frame_type: int) -> wire.RemoteProcessControlFrame:
        guid = str(self._guid_allocator.next_guid())
        if not UUID(guid).int:
            raise ValueError("Control frame guid_allocator must return a nonzero UUID")
        return wire.RemoteProcessControlFrame(
            frame_guid=guid, client_id=self.config.client_id, frame_type=frame_type,
            create_time_millis=time.time_ns() // 1_000_000,
        )

    async def run(self, channel: aio.Channel, ready: asyncio.Future[str]) -> None:
        call = RemoteProcessLifecycleStub(channel).Control()
        write_lock = asyncio.Lock()
        workers: list[asyncio.Task[None]] = []
        image_session = None
        try:
            try:
                session_guid = await asyncio.wait_for(
                    self._handshake(call), self.config.handshake_timeout_seconds,
                )
            except asyncio.TimeoutError as exc:
                raise TimeoutError(
                    f"Odin control handshake timed out for client {self.config.client_id} "
                    f"at {self.config.host}:{self.config.port}"
                ) from exc
            ready.set_result(session_guid)
            if self._images is not None:
                async def send(kind, correlation, payload):
                    response = self._frame(kind)
                    response.correlation_guid = correlation
                    if kind == wire.COMMAND_RESULT:
                        response.command_result.CopyFrom(payload)
                    elif kind == wire.ERROR:
                        response.error.CopyFrom(payload)
                    else:
                        response.process_runtime_meta.CopyFrom(payload)
                    async with write_lock:
                        await self._write(call, response)
                image_session = self._images.session(send)
                image_session.resume()
            workers = [
                asyncio.create_task(self._receive(call, write_lock, session_guid, image_session)),
                asyncio.create_task(self._heartbeat(call, write_lock)),
            ]
            done, _ = await asyncio.wait(workers, return_when=asyncio.FIRST_COMPLETED)
            # Prefer the peer's terminal frame/status over a simultaneous heartbeat failure.
            receiver, heartbeat = workers
            if receiver in done:
                receiver.result()
            elif call.done():
                await receiver
            else:
                heartbeat.result()
        finally:
            call.cancel()
            for worker in workers:
                worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            if image_session is not None:
                await image_session.close()

    async def _handshake(self, call: aio.StreamStreamCall) -> str:
        muster = self._frame(wire.CLIENT_MUSTER)
        muster.client_muster.CopyFrom(wire.ClientMuster(
            client_id=self.config.client_id, client_guid=self.config.client_guid,
            client_path=self.config.client_path, host=socket.gethostname(), runtime="python",
        ))
        await self._write(call, muster)
        response = await call.read()
        self._validate_frame(response)
        if response.frame_type != wire.CLIENT_READY or not response.HasField("client_ready"):
            raise ControlProtocolError("Expected CLIENT_READY after CLIENT_MUSTER")
        return self._validate_ready(response)

    def _validate_frame(self, frame: wire.RemoteProcessControlFrame) -> None:
        if frame is aio.EOF:
            raise ConnectionError("Odin control stream closed")
        if frame.client_id != self.config.client_id:
            raise ControlProtocolError(f"Control frame has unexpected client_id {frame.client_id}")
        if frame.frame_type == wire.APOPTOSIS:
            raise ProcessorRejectedError(f"Odin control APOPTOSIS: {frame.error.message}")
        if frame.frame_type == wire.ERROR:
            raise ControlProtocolError(f"Odin control {frame.error.error_code}: {frame.error.message}")

    def _validate_ready(self, frame: wire.RemoteProcessControlFrame) -> str:
        if frame.client_ready.client_id != self.config.client_id or not frame.client_ready.session_guid:
            raise ControlProtocolError("CLIENT_READY has invalid client_id or empty session_guid")
        return frame.client_ready.session_guid

    async def _receive(
        self, call: aio.StreamStreamCall, write_lock: asyncio.Lock, session_guid: str, image_session=None,
    ) -> None:
        while True:
            frame = await call.read()
            self._validate_frame(frame)
            if frame.frame_type == wire.CLIENT_READY:
                if self._validate_ready(frame) != session_guid:
                    raise ControlProtocolError("CLIENT_READY changed session within the same control stream")
                continue
            if frame.frame_type == wire.HEARTBEAT:
                continue
            if image_session is not None:
                await image_session.submit(frame)
                continue
            response = self._frame(wire.ERROR)
            response.correlation_guid = frame.correlation_guid or frame.frame_guid
            response.error.CopyFrom(wire.ErrorFrame(
                error_code="UNSUPPORTED_COMMAND",
                message=f"Python registration client does not execute control command {frame.frame_type}",
            ))
            self._logger.warning("Rejected control command %s: execution is not installed", frame.frame_type)
            async with write_lock:
                await self._write(call, response)

    async def _heartbeat(self, call: aio.StreamStreamCall, write_lock: asyncio.Lock) -> None:
        while True:
            await asyncio.sleep(self.config.heartbeat_interval_seconds)
            frame = self._frame(wire.HEARTBEAT)
            frame.heartbeat.CopyFrom(wire.HeartbeatFrame(
                timestamp_millis=frame.create_time_millis, status="Running",
            ))
            async with write_lock:
                await self._write(call, frame)

    @staticmethod
    async def _write(call: aio.StreamStreamCall, frame: wire.RemoteProcessControlFrame) -> None:
        try:
            await call.write(frame)
        except asyncio.InvalidStateError as exc:
            if not call.done():
                raise
            code = await call.code()
            message = f"Odin control stream closed during send: {code}, {await call.details()}"
            if code in (
                grpc.StatusCode.OK, grpc.StatusCode.UNAVAILABLE,
                grpc.StatusCode.DEADLINE_EXCEEDED, grpc.StatusCode.INTERNAL,
            ):
                raise ConnectionError(message) from exc
            raise ControlProtocolError(message) from exc
