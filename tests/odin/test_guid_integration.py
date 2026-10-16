import asyncio
from unittest.mock import Mock

from heist.manhattan.client import ManhattanClient
from odin.proc.client import GrpcRemoteProcessManagerClient
from odin.proc.config import GrpcControlConfig
from odin.protocol.generated import remote_process_lifecycle_pb2 as wire
from pinecone.service.identity import ServiceIdentity
from pinecone.util.guid import DefaultGuid64Allocator, UUIDV7GuidAllocator, WorkerIdAssigner


class RootTransport:
    def __init__(self) -> None:
        self.bodies: list[dict] = []

    async def post(self, url: str, body: dict) -> dict:
        self.bodies.append(body)
        return {"accepted": True, "insRootGuid": "019e62b9-62c0-7e08-a9a7-f2df92900004"}


def test_host_allocator_is_shared_across_http_and_rpc() -> None:
    worker = Mock(spec=WorkerIdAssigner)
    worker.assign_worker_id.return_value = 42
    numeric_ids = DefaultGuid64Allocator(worker)
    guids = Mock(wraps=UUIDV7GuidAllocator())
    config = GrpcControlConfig(
        host="odin.test", port=443, client_id=numeric_ids.next_guid_i64(),
        client_guid=str(guids.next_guid()), client_path="/tests/shared-allocator",
    )
    control = GrpcRemoteProcessManagerClient(config, guid_allocator=guids)
    transport = RootTransport()
    manhattan = ManhattanClient("https://manhattan.test", transport=transport, guid_allocator=guids)
    first = control._frame(wire.CLIENT_MUSTER)
    identity = ServiceIdentity(
        service_guid="019e62b9-62c0-7e08-a9a7-f2df92900002",
        runtime_guid="019e62b9-62c0-7e08-a9a7-f2df92900003", service_name="tests",
    )
    asyncio.run(manhattan.start_instance_root(identity, "GuidTest"))
    second = control._frame(wire.HEARTBEAT)
    assert guids.next_guid.call_count == 4
    assert manhattan.guid_allocator is guids
    assert first.client_id == second.client_id == config.client_id > 0
    values = [config.client_guid, first.frame_guid, transport.bodies[0]["eventId"], second.frame_guid]
    assert len(set(values)) == 4
    assert all(guids.parse(value).value.version == 7 for value in values)


def test_manhattan_default_generates_uuid7() -> None:
    client = ManhattanClient("https://manhattan.test")
    assert client.guid_allocator.next_guid().value.version == 7
