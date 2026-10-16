import asyncio
from collections.abc import AsyncIterator, Callable
from uuid import uuid4

import grpc

from odin.protocol.generated import processor_lifecycle_pb2 as registry
from odin.protocol.generated import processor_lifecycle_pb2_grpc as registry_rpc
from odin.protocol.generated import remote_process_lifecycle_pb2 as wire
from odin.protocol.generated import remote_process_lifecycle_pb2_grpc as control_rpc


class OdinPeer(registry_rpc.ProcessorLifecycleServicer, control_rpc.RemoteProcessLifecycleServicer):
    def __init__(self) -> None:
        self.musters: list[wire.RemoteProcessControlFrame] = []
        self.joins: list[registry.RegimentJoinRequest] = []
        self.frames: list[wire.RemoteProcessControlFrame] = []
        self.streams: list[asyncio.Queue[wire.RemoteProcessControlFrame | None]] = []
        self.active_streams = 0
        self.ready_delay = 0.0
        self.join_delay = 0.0
        self.duplicate_ready = False
        self.wrong_ready_id = False
        self.wrong_join_id = False
        self.join_errors: list[str] = []
        self.join_status: grpc.StatusCode | None = None
        self.cancelled_joins = 0
        self.server: grpc.aio.Server | None = None

    async def start(self) -> int:
        self.server = grpc.aio.server()
        registry_rpc.add_ProcessorLifecycleServicer_to_server(self, self.server)
        control_rpc.add_RemoteProcessLifecycleServicer_to_server(self, self.server)
        port = self.server.add_insecure_port("127.0.0.1:0")
        await self.server.start()
        return port

    async def stop(self) -> None:
        if self.server is not None:
            await self.server.stop(0)
            await self.server.wait_for_termination()

    async def Control(
        self, request_iterator: AsyncIterator[wire.RemoteProcessControlFrame],
        context: grpc.aio.ServicerContext,
    ) -> AsyncIterator[wire.RemoteProcessControlFrame]:
        muster = await anext(request_iterator)
        self.musters.append(muster)
        outgoing: asyncio.Queue[wire.RemoteProcessControlFrame | None] = asyncio.Queue()
        self.streams.append(outgoing)
        self.active_streams += 1
        reader: asyncio.Task[None] | None = None
        try:
            await asyncio.sleep(self.ready_delay)
            ready = wire.RemoteProcessControlFrame(
                frame_guid=str(uuid4()), client_id=muster.client_id, frame_type=wire.CLIENT_READY,
                client_ready=wire.ClientReady(
                    client_id=muster.client_id + int(self.wrong_ready_id), session_guid=str(uuid4()),
                ),
            )
            yield ready
            if self.duplicate_ready:
                yield ready
            reader = asyncio.create_task(self._consume(request_iterator))
            while True:
                frame = await outgoing.get()
                if frame is None:
                    await context.abort(grpc.StatusCode.UNAVAILABLE, "test disconnect")
                yield frame
        finally:
            self.active_streams -= 1
            if reader is not None:
                reader.cancel()
                await asyncio.gather(reader, return_exceptions=True)

    async def _consume(self, iterator: AsyncIterator[wire.RemoteProcessControlFrame]) -> None:
        async for frame in iterator:
            self.frames.append(frame)

    async def JoinRegiment(
        self, request: registry.RegimentJoinRequest, context: grpc.aio.ServicerContext,
    ) -> registry.RegimentJoinResponse:
        self.joins.append(request)
        try:
            await asyncio.sleep(self.join_delay)
        except asyncio.CancelledError:
            self.cancelled_joins += 1
            raise
        if self.join_status is not None:
            await context.abort(self.join_status, "test admission rejection")
        if self.join_errors:
            return registry.RegimentJoinResponse(error_msg=self.join_errors.pop(0))
        return registry.RegimentJoinResponse(
            guid="019e62b9-62c0-7e08-a9a7-f2df92900003", name=request.node_name,
            control_client_id=request.client_id + int(self.wrong_join_id),
            cluster_path="/tests", cluster_name="tests", queue_name="python-test",
        )


async def eventually(predicate: Callable[[], bool], *, timeout: float = 2) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() >= deadline:
            raise AssertionError("Expected test state was not reached")
        await asyncio.sleep(0.005)
