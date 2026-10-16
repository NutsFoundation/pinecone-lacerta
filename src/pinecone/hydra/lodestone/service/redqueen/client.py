from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import logging
import time
from typing import Awaitable, Callable

import grpc
from grpc import aio

from pinecone.hydra.lodestone.service.arch.models import (
    ServiceDeclaration,
    ServiceEndpoint,
    ServiceInstance,
    ServiceMeta,
    ServiceRegistration,
)
from pinecone.hydra.lodestone.service.arch.network import NetworkMetadata, merge_runtime_node_metadata
from pinecone.hydra.lodestone.service.redqueen.protocol import service_control_pb2 as control
from pinecone.hydra.lodestone.service.redqueen.protocol import service_control_pb2_grpc as control_grpc
from pinecone.hydra.lodestone.service.redqueen.protocol import service_meta_pb2 as meta
from pinecone.hydra.lodestone.service.redqueen.protocol import service_meta_pb2_grpc as meta_grpc
from pinecone.util.guid import GuidAllocator, UUIDV7GuidAllocator


@dataclass(frozen=True)
class RedQueenConfig:
    host: str
    port: int
    client_id: int
    client_name: str
    client_guid: str = ""
    insecure: bool = True
    transport_version: str = "redqueen-grpc-service-control/1.0"
    command_timeout_seconds: float = 5
    heartbeat_interval_seconds: float = 5
    auto_reconnect: bool = True
    reconnect_initial_seconds: float = 0.5
    reconnect_max_seconds: float = 5

    @property
    def address(self) -> str:
        return f"{self.host}:{self.port}"


class RedQueenClient:
    """Small RedQueen client for service identity and lifecycle registration."""

    def __init__(
        self,
        config: RedQueenConfig,
        *,
        guid_allocator: GuidAllocator | None = None,
        logger: logging.Logger | None = None,
        on_shutdown: Callable[[str], Awaitable[None] | None] | None = None,
    ) -> None:
        if config.port < 1 or config.port > 65535:
            raise ValueError("RedQueen port must be between 1 and 65535")
        if config.client_id < 0:
            raise ValueError("RedQueen client_id cannot be negative")
        self.config = config
        self.guid_allocator = guid_allocator or UUIDV7GuidAllocator()
        self.logger = logger or logging.getLogger(__name__)
        self.on_shutdown = on_shutdown
        self._channel: aio.Channel | None = None
        self._control: aio.StreamStreamCall | None = None
        self._control_stub: control_grpc.ServiceControlStub | None = None
        self._meta_stub: meta_grpc.ServiceMetaStub | None = None
        self._session_guid = ""
        self._instance: ServiceRegistration | None = None
        self._registration_request: dict[str, object] | None = None
        self._pending: dict[str, asyncio.Future[control.ServiceControlFrame]] = {}
        self._receiver: asyncio.Task[None] | None = None
        self._heartbeat: asyncio.Task[None] | None = None
        self._reconnect: asyncio.Task[None] | None = None
        self._stop = False
        self._lock = asyncio.Lock()

    @property
    def session_guid(self) -> str:
        return self._session_guid

    @property
    def instance(self) -> ServiceRegistration | None:
        return self._instance

    async def start(self) -> None:
        self._stop = False
        await self._connect()

    async def query_service_meta_by_path(self, path: str) -> ServiceMeta | None:
        await self._ensure_channel()
        assert self._meta_stub is not None
        reply = await self._meta_stub.QueryServiceMetaByPath(
            meta.QueryServiceMetaByPathRequest(path=path),
            timeout=self.config.command_timeout_seconds,
        )
        item = reply.meta
        if not item.guid:
            return None
        return ServiceMeta(
            guid=item.guid,
            name=item.name,
            full_name=item.fullName,
            type=item.type,
            service_type=item.serviceType,
            display_name=item.displayName,
            description=item.description,
            primary_impl_lang=item.primaryImplLang,
        )

    async def ensure_service(
        self,
        declaration: ServiceDeclaration,
        *,
        create: bool = True,
    ) -> str:
        existing = await self.query_service_meta_by_path(declaration.path)
        if existing is not None:
            return existing.guid
        if not create:
            raise LookupError(f"RedQueen service does not exist: {declaration.path}")
        await self._ensure_channel()
        assert self._meta_stub is not None
        parent, _, name = declaration.path.rpartition("/")
        parent = parent or "/"
        reply = await self._meta_stub.CreateNewService(
            meta.CreateNewServiceRequest(
                parentAppPath=parent,
                meta=meta.ServiceMetaDTO(
                    name=declaration.name or name,
                    type=declaration.type,
                    serviceType=declaration.service_type,
                    displayName=declaration.display_name,
                    description=declaration.description,
                    fullName=declaration.path,
                    scenario=declaration.scenario,
                    primaryImplLang=declaration.primary_impl_lang,
                    extraInformation=json.dumps({"path": declaration.path}, separators=(",", ":")),
                ),
            ),
            timeout=self.config.command_timeout_seconds,
        )
        if not reply.guid:
            raise RuntimeError(f"RedQueen did not return a service GUID for {declaration.path}")
        return reply.guid

    async def register(
        self,
        service_guid: str,
        *,
        endpoint: ServiceEndpoint | None = None,
        deploy_guid: str = "",
        instance_guid: str = "",
        version: str = "",
        zone: str = "",
        weight: int = 0,
        tags: tuple[str, ...] = (),
        metadata: dict[str, object] | None = None,
        heartbeat_interval_millis: int = 0,
        lease_timeout_millis: int = 0,
        runtime_node_id: str = "",
        runtime_node_alias: str = "",
        runtime_node_metadata: dict[str, object] | None = None,
        runtime_node_network: NetworkMetadata | None = None,
    ) -> ServiceRegistration:
        if not service_guid.strip():
            raise ValueError("service_guid is required")
        endpoint = endpoint or ServiceEndpoint()
        if instance_guid == "":
            instance_guid = str(self.guid_allocator.next_guid())
        request = {
            "service_guid": service_guid,
            "endpoint": endpoint,
            "deploy_guid": deploy_guid,
            "instance_guid": instance_guid,
            "version": version,
            "zone": zone,
            "weight": weight,
            "tags": tags,
            "metadata": metadata or {},
            "heartbeat_interval_millis": heartbeat_interval_millis,
            "lease_timeout_millis": lease_timeout_millis,
            "runtime_node_id": runtime_node_id,
            "runtime_node_alias": runtime_node_alias,
            "runtime_node_metadata": merge_runtime_node_metadata(runtime_node_metadata, runtime_node_network),
            "runtime_node_network": runtime_node_network,
        }
        self._registration_request = request
        await self._ensure_connected()
        frame = self._base(control.REGISTER_SERVICE)
        frame.registerService.CopyFrom(control.RegisterServiceCommand(
            serviceGuid=service_guid,
            deployGuid=deploy_guid,
            endpointProtocol=endpoint.protocol,
            endpointHost=endpoint.host,
            endpointPort=endpoint.port,
            endpointPath=endpoint.path,
            endpointAddress=endpoint.address,
            version=version,
            zone=zone,
            weight=weight,
            tags=list(tags),
            metadataJson=json.dumps(metadata or {}, separators=(",", ":")),
            heartbeatIntervalMillis=heartbeat_interval_millis,
            leaseTimeoutMillis=lease_timeout_millis,
            instanceGuid=instance_guid,
            runtimeNodeId=runtime_node_id,
            runtimeNodeAlias=runtime_node_alias,
            runtimeNodeMetadataJson=json.dumps(
                merge_runtime_node_metadata(runtime_node_metadata, runtime_node_network),
                separators=(",", ":"),
            ),
        ))
        response = await self._request(frame)
        if response.frameType != control.REGISTER_ACCEPTED:
            raise RuntimeError(f"RedQueen expected REGISTER_ACCEPTED, got {response.frameType}")
        accepted = response.registerAccepted
        self._instance = ServiceRegistration(
            service_guid=accepted.serviceGuid or service_guid,
            instance_guid=accepted.instanceGuid or instance_guid,
            session_guid=accepted.sessionGuid or self._session_guid,
            status=accepted.status,
            register_time_millis=accepted.registerTimeMillis,
            expire_time_millis=accepted.expireTimeMillis,
        )
        if self._heartbeat is None or self._heartbeat.done():
            self._heartbeat = asyncio.create_task(self._heartbeat_loop())
        return self._instance

    async def deregister(self, reason: str = "Shutdown") -> None:
        instance = self._instance
        if instance is None or self._control is None:
            return
        frame = self._base(control.DEREGISTER)
        frame.deregister.CopyFrom(control.DeregisterCommand(
            instanceGuid=instance.instance_guid, reason=reason,
        ))
        try:
            response = await self._request(frame)
            if response.frameType != control.DEREGISTERED:
                raise RuntimeError(f"RedQueen expected DEREGISTERED, got {response.frameType}")
        finally:
            self._instance = None
            self._registration_request = None

    async def stop(self) -> None:
        self._stop = True
        for task in (self._heartbeat, self._reconnect):
            if task is not None:
                task.cancel()
        await asyncio.gather(*(task for task in (self._heartbeat, self._reconnect) if task), return_exceptions=True)
        self._heartbeat = self._reconnect = None
        await self.deregister()
        await self._disconnect()

    async def _connect(self) -> None:
        async with self._lock:
            if self._control is not None:
                return
            if self.config.insecure:
                self._channel = grpc.aio.insecure_channel(self.config.address)
            else:
                self._channel = grpc.aio.secure_channel(
                    self.config.address, grpc.ssl_channel_credentials(),
                )
            self._control_stub = control_grpc.ServiceControlStub(self._channel)
            self._meta_stub = meta_grpc.ServiceMetaStub(self._channel)
            self._control = self._control_stub.Control()
            frame = self._base(control.CLIENT_MUSTER)
            frame.clientMuster.CopyFrom(control.ClientMuster(
                clientId=self.config.client_id,
                clientName=self.config.client_name,
                transportVersion=self.config.transport_version,
                attributes={"clientGuid": self.config.client_guid},
            ))
            await self._control.write(frame)
            response = await asyncio.wait_for(
                self._control.read(), self.config.command_timeout_seconds,
            )
            if response is aio.EOF or response.frameType != control.CLIENT_READY:
                raise RuntimeError("RedQueen expected CLIENT_READY")
            if response.clientReady.clientId != self.config.client_id or not response.clientReady.sessionGuid:
                raise RuntimeError("RedQueen CLIENT_READY identity is invalid")
            self._session_guid = response.clientReady.sessionGuid
            self._receiver = asyncio.create_task(self._receive_loop())
            self.logger.info("RedQueen connected: %s session=%s", self.config.address, self._session_guid)

    async def _disconnect(self) -> None:
        receiver = self._receiver
        self._receiver = None
        if receiver is not None and receiver is not asyncio.current_task():
            receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)
        control_call = self._control
        self._control = None
        self._session_guid = ""
        if control_call is not None:
            control_call.cancel()
        channel = self._channel
        self._channel = None
        self._control_stub = None
        self._meta_stub = None
        if channel is not None:
            await channel.close()

    async def _ensure_channel(self) -> None:
        if self._channel is None:
            await self._connect()

    async def _ensure_connected(self) -> None:
        if self._control is None:
            await self._connect()

    def _base(self, frame_type: int) -> control.ServiceControlFrame:
        return control.ServiceControlFrame(
            frameGuid=str(self.guid_allocator.next_guid()),
            clientId=self.config.client_id,
            sessionGuid=self._session_guid,
            createTimeMillis=time.time_ns() // 1_000_000,
            frameType=frame_type,
        )

    async def _request(self, frame: control.ServiceControlFrame) -> control.ServiceControlFrame:
        if self._control is None:
            raise ConnectionError("RedQueen control stream is unavailable")
        future = asyncio.get_running_loop().create_future()
        self._pending[frame.frameGuid] = future
        try:
            await self._control.write(frame)
            return await asyncio.wait_for(future, self.config.command_timeout_seconds)
        finally:
            self._pending.pop(frame.frameGuid, None)

    async def _receive_loop(self) -> None:
        try:
            assert self._control is not None
            while True:
                frame = await self._control.read()
                if frame is aio.EOF:
                    raise ConnectionError("RedQueen control stream closed")
                if frame.frameType == control.SHUTDOWN_SERVICE:
                    await self._accept_shutdown(frame)
                    continue
                correlation = frame.correlationGuid
                future = self._pending.get(correlation)
                if future is None:
                    continue
                if frame.frameType == control.ERROR:
                    future.set_exception(RuntimeError(f"RedQueen {frame.error.code}: {frame.error.message}"))
                elif not future.done():
                    future.set_result(frame)
        except asyncio.CancelledError:
            raise
        except BaseException as error:
            for future in tuple(self._pending.values()):
                if not future.done():
                    future.set_exception(error)
            await self._disconnect()
            if self.config.auto_reconnect and not self._stop and self._registration_request is not None:
                self._reconnect = asyncio.create_task(self._reconnect_loop())

    async def _accept_shutdown(self, frame: control.ServiceControlFrame) -> None:
        accepted = self._base(control.SHUTDOWN_ACCEPTED)
        accepted.correlationGuid = frame.frameGuid
        accepted.shutdownAccepted.CopyFrom(control.ShutdownServiceAccepted(
            instanceGuid=frame.shutdownService.instanceGuid,
            reason=frame.shutdownService.reason,
        ))
        if self._control is not None:
            await self._control.write(accepted)
        if self.on_shutdown is not None:
            result = self.on_shutdown(frame.shutdownService.reason)
            if result is not None:
                await result

    async def _heartbeat_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self.config.heartbeat_interval_seconds)
                if self._control is None or self._instance is None:
                    continue
                frame = self._base(control.HEARTBEAT)
                frame.heartbeat.CopyFrom(control.Heartbeat(
                    instanceGuid=self._instance.instance_guid,
                    status="ONLINE",
                    clientTimeMillis=time.time_ns() // 1_000_000,
                ))
                await self._control.write(frame)
        except asyncio.CancelledError:
            raise

    async def _reconnect_loop(self) -> None:
        delay = self.config.reconnect_initial_seconds
        while not self._stop and self._registration_request is not None:
            try:
                await asyncio.sleep(delay)
                await self._connect()
                request = self._registration_request
                if request is not None:
                    await self.register(**request)
                return
            except asyncio.CancelledError:
                raise
            except BaseException as error:
                self.logger.warning("RedQueen reconnect failed: %s", error)
                delay = min(delay * 2, self.config.reconnect_max_seconds)
