import asyncio
from datetime import datetime
from unittest.mock import Mock

import pytest

from heist.architecture.arch_heist import ArchHeist
from heist.artifact import ArtifactResult, TerminationReason
from heist.manhattan.client import ManhattanClient
from heist.manhattan.models import HeistTask
from heist.registry.heist_registry import HeistRegistry
from heist.resident.resident_heistotron import ResidentHeistotron
from pinecone.service.identity import ServiceIdentity
from pinecone.util.guid import UUIDGUID, UUIDV7GuidAllocator


class GreetingDragonKingHeist(ArchHeist):
    @classmethod
    def heist_name(cls) -> str:
        return "GreetingDragonKing"


class FakeTransport:
    def __init__(self) -> None:
        self.posts: list[tuple[str, dict]] = []

    async def get(self, url: str, params: dict | None = None):
        page = int((params or {}).get("page", 1))
        records = {
            1: [{
                "taskGuid": "019e62b9-62c0-7e08-a9a7-f2df92900001",
                "heistName": "GreetingDragonKing",
                "heistCode": "greeting-dragon-king",
                "serviceGuid": "019e62b9-62c0-7e08-a9a7-f2df92900002",
                "dispatchMode": "Resident",
                "enable": 1,
            }],
            2: [{
                "taskGuid": "019e62b9-62c0-7e08-a9a7-f2df92900003",
                "heistName": "MissingResidentHeist",
                "heistCode": "missing-resident-heist",
                "serviceGuid": "019e62b9-62c0-7e08-a9a7-f2df92900002",
                "dispatchMode": "Resident",
                "enable": 1,
            }],
        }
        return {"code": 200, "data": {"total": 2, "records": records.get(page, [])}}

    async def post(self, url: str, body: dict):
        self.posts.append((url, body))
        if url.endswith("/instance-root/start"):
            return {
                "accepted": True,
                "eventId": body["eventId"],
                "insRootGuid": "019e62b9-62c0-7e08-a9a7-f2df92900004",
            }
        return {"accepted": True, "eventId": body["eventId"]}


def test_synchronize_pages_and_reports_registered_heists() -> None:
    async def run():
        transport = FakeTransport()
        allocator = Mock(spec=UUIDV7GuidAllocator)
        allocator.next_guid.return_value = UUIDGUID.parse("019e62b9-62c0-7e08-a9a7-f2df92900005")
        client = ManhattanClient(
            "http://manhattan.test",
            transport=transport,
            guid_allocator=allocator,
        )
        registry = HeistRegistry()
        registry.register(GreetingDragonKingHeist)
        heistotron = ResidentHeistotron(
            ServiceIdentity(
                service_guid="019e62b9-62c0-7e08-a9a7-f2df92900002",
                runtime_guid="019e62b9-62c0-7e08-a9a7-f2df92900006",
                service_name="Zeus",
            ),
            registry,
            client,
            clock=lambda: datetime(2026, 7, 15, 12, 30, 0),
        )

        result = await heistotron.synchronize(page_size=1)
        again = await heistotron.synchronize(page_size=1)

        assert result.discovered == 2
        assert result.reported == ("GreetingDragonKing",)
        assert result.missing == ("MissingResidentHeist",)
        assert again.reported == ()
        root_posts = [item for item in transport.posts if item[0].endswith("/instance-root/start")]
        report_posts = [item for item in transport.posts if item[0].endswith("/report/instance")]
        assert len(root_posts) == 1
        assert len(report_posts) == 1
        assert allocator.next_guid.call_count == 2
        assert all(body["eventId"] == str(allocator.next_guid.return_value) for _, body in transport.posts)
        assert report_posts[0][1]["instanceName"] == "GreetingDragonKing-2026_07_15_12_30_00"
        assert report_posts[0][1]["hierarchy"] == "Master"
        assert "manhattanHierarchy" not in report_posts[0][1]

    asyncio.run(run())


class FakeExecution:
    def __init__(self, result: ArtifactResult) -> None:
        self.result = result

    async def wait_started(self) -> None:
        return None

    async def wait(self) -> ArtifactResult:
        return self.result


class FakeArtifactRuntime:
    def __init__(self, execution: FakeExecution) -> None:
        self.execution = execution
        self.calls = []

    async def start(self, artifact, **kwargs):
        self.calls.append((artifact, kwargs))
        return self.execution


def test_ephemeral_execution_reports_standard_instance_lifecycle() -> None:
    async def run():
        transport = FakeTransport()
        client = ManhattanClient("http://manhattan.test", transport=transport)
        heistotron = ResidentHeistotron(
            ServiceIdentity(
                service_guid="019e62b9-62c0-7e08-a9a7-f2df92900002",
                runtime_guid="019e62b9-62c0-7e08-a9a7-f2df92900006",
                service_name="Zeus",
            ),
            HeistRegistry(),
            client,
            clock=lambda: datetime(2026, 7, 15, 12, 30, 0),
        )
        task = HeistTask(
            task_guid="019e62b9-62c0-7e08-a9a7-f2df92900001",
            heist_name="EphemeralDragonKing",
            heist_code="ephemeral-dragon-king",
            service_guid="019e62b9-62c0-7e08-a9a7-f2df92900002",
            dispatch_mode="Ephemeral",
            enable=True,
            image_address="red://artifact.whl",
        )
        execution = FakeExecution(ArtifactResult(
            "019e62b9-62c0-7e08-a9a7-f2df92900009",
            TerminationReason.Completed,
            0,
            1,
            2,
        ))
        runtime = FakeArtifactRuntime(execution)

        result = await heistotron.execute_ephemeral(task, runtime, object(), mode="Subprocess")

        assert result.reason == TerminationReason.Completed
        reports = [body for url, body in transport.posts if url.endswith("/report/instance")]
        assert [body["status"] for body in reports] == ["Registered", "Running", "Finished"]
        assert reports[-1]["latestExitCode"] == 0
        assert runtime.calls[0][1]["mode"] == "Subprocess"

    asyncio.run(run())


def test_resident_task_cannot_use_ephemeral_execution_path() -> None:
    async def run():
        transport = FakeTransport()
        client = ManhattanClient("http://manhattan.test", transport=transport)
        heistotron = ResidentHeistotron(
            ServiceIdentity(
                service_guid="019e62b9-62c0-7e08-a9a7-f2df92900002",
                runtime_guid="019e62b9-62c0-7e08-a9a7-f2df92900006",
                service_name="Zeus",
            ),
            HeistRegistry(),
            client,
        )
        task = HeistTask(
            task_guid="019e62b9-62c0-7e08-a9a7-f2df92900001",
            heist_name="ResidentDragonKing",
            heist_code="resident-dragon-king",
            service_guid="019e62b9-62c0-7e08-a9a7-f2df92900002",
            dispatch_mode="Resident",
            enable=True,
        )

        with pytest.raises(ValueError, match="Ephemeral"):
            await heistotron.execute_ephemeral(task, object(), object(), mode="Subprocess")
        assert transport.posts == []

    asyncio.run(run())
