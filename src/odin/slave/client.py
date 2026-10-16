from collections.abc import Mapping
from dataclasses import dataclass

from grpc import aio

from odin.proc.errors import ControlProtocolError, ProcessorRejectedError
from odin.protocol.generated.processor_lifecycle_pb2 import RegimentJoinRequest
from odin.protocol.generated.processor_lifecycle_pb2_grpc import ProcessorLifecycleStub


class ProcessorRegistrationError(RuntimeError):
    """Registration was not accepted; retry is permitted by the existing protocol."""


@dataclass(frozen=True)
class ProcessorRegistration:
    guid: str
    name: str
    client_id: int
    cluster_path: str
    cluster_name: str
    priority: int
    queue_name: str
    queue_max_capacity: int
    queue_min_capacity: int
    queue_runtime_instance_capacity: int


class GrpcProcessorLifecycleClient:
    def __init__(self, channel: aio.Channel) -> None:
        self._stub = ProcessorLifecycleStub(channel)

    async def join_regiment(
        self, node_name: str, client_id: int, metadata: Mapping[str, str], *, timeout: float,
    ) -> ProcessorRegistration:
        response = await self._stub.JoinRegiment(
            RegimentJoinRequest(node_name=node_name, client_id=client_id, metadata=metadata),
            timeout=timeout,
        )
        if response.error_msg:
            if response.error_msg.strip().startswith("[!Apoptosis]"):
                raise ProcessorRejectedError(f"Processor {node_name}: {response.error_msg}")
            raise ProcessorRegistrationError(f"Processor {node_name}: {response.error_msg}")
        if response.name != node_name or response.control_client_id != client_id or not response.guid:
            raise ControlProtocolError(f"JoinRegiment returned an invalid Incorporated identity for {node_name}")
        return ProcessorRegistration(
            guid=response.guid, name=response.name, client_id=response.control_client_id,
            cluster_path=response.cluster_path, cluster_name=response.cluster_name,
            priority=response.priority, queue_name=response.queue_name,
            queue_max_capacity=response.queue_max_capacity,
            queue_min_capacity=response.queue_min_capacity,
            queue_runtime_instance_capacity=response.queue_runtime_instance_capacity,
        )
