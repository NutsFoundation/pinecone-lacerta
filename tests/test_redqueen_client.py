from __future__ import annotations

import asyncio
import time

import grpc

from pinecone.hydra.lodestone.service.arch import ServiceEndpoint
from pinecone.hydra.lodestone.service.redqueen import RedQueenClient, RedQueenConfig
from pinecone.hydra.lodestone.service.redqueen.protocol import service_control_pb2 as control
from pinecone.hydra.lodestone.service.redqueen.protocol import service_control_pb2_grpc as control_grpc
from pinecone.hydra.lodestone.service.redqueen.protocol import service_meta_pb2 as meta
from pinecone.hydra.lodestone.service.redqueen.protocol import service_meta_pb2_grpc as meta_grpc


class _Control(control_grpc.ServiceControlServicer):
    async def Control(self, request_iterator, context):  # noqa: N802
        async for request in request_iterator:
            if request.frameType == control.CLIENT_MUSTER:
                yield control.ServiceControlFrame(
                    frameGuid="ready",
                    clientId=request.clientId,
                    frameType=control.CLIENT_READY,
                    clientReady=control.ClientReady(clientId=request.clientId, sessionGuid="session-1"),
                )
            elif request.frameType == control.REGISTER_SERVICE:
                item = request.registerService
                yield control.ServiceControlFrame(
                    frameGuid="accepted",
                    correlationGuid=request.frameGuid,
                    clientId=request.clientId,
                    frameType=control.REGISTER_ACCEPTED,
                    registerAccepted=control.RegisterServiceAccepted(
                        serviceGuid=item.serviceGuid,
                        instanceGuid=item.instanceGuid,
                        sessionGuid=request.sessionGuid,
                        status="ONLINE",
                        registerTimeMillis=int(time.time() * 1000),
                    ),
                )
            elif request.frameType == control.DEREGISTER:
                yield control.ServiceControlFrame(
                    frameGuid="deregistered",
                    correlationGuid=request.frameGuid,
                    clientId=request.clientId,
                    frameType=control.DEREGISTERED,
                    deregistered=control.Deregistered(
                        instanceGuid=request.deregister.instanceGuid, status="OFFLINE",
                    ),
                )


class _Meta(meta_grpc.ServiceMetaServicer):
    async def QueryServiceMetaByPath(self, request, context):  # noqa: N802
        return meta.ServiceMetaReply(meta=meta.ServiceMetaDTO(guid="service-1", name="edge"))


def test_redqueen_registers_without_endpoint_and_deregisters() -> None:
    async def run() -> None:
        server = grpc.aio.server()
        control_grpc.add_ServiceControlServicer_to_server(_Control(), server)
        meta_grpc.add_ServiceMetaServicer_to_server(_Meta(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()
        client = RedQueenClient(RedQueenConfig(
            "127.0.0.1", port, 1001, "test-client", heartbeat_interval_seconds=60,
        ))
        try:
            await client.start()
            registration = await client.register("service-1", endpoint=ServiceEndpoint())
            assert registration.service_guid == "service-1"
            assert registration.status == "ONLINE"
        finally:
            await client.stop()
            await server.stop(0)

    asyncio.run(run())
