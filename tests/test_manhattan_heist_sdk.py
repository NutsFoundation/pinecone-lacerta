import asyncio

import pytest

from heist.manhattan.client import ManhattanClient
from heist.manhattan.models import HeistInstanceStatus, HeistTaskDeclaration
from pinecone.service.identity import ServiceIdentity


IDENTITY = ServiceIdentity(
    service_guid="019e62b9-62c0-7e08-a9a7-f2df92900002",
    runtime_guid="019e62b9-62c0-7e08-a9a7-f2df92900006",
    service_name="Zeus",
)


class RegistrationTransport:
    def __init__(self, existing=None):
        self.existing = existing
        self.posts = []

    async def get(self, url, params=None):
        if url.endswith("/task/page"):
            return {"code": 200, "data": {"total": 1 if self.existing else 0, "records": [self.existing] if self.existing else []}}
        raise AssertionError(url)

    async def post(self, url, body):
        self.posts.append((url, body))
        if url.endswith("/task/resident/register"):
            if self.existing is None:
                self.existing = {
                    **body,
                    "guid": "019e62b9-62c0-7e08-a9a7-f2df92900007",
                    "dispatchMode": "Resident",
                }
                return {"code": 200, "data": {"task": self.existing, "created": True, "updated": False}}
            if body["policy"] == "ignore":
                return {"code": 200, "data": {"task": self.existing, "created": False, "updated": False}}
            self.existing = {
                **self.existing,
                **{key: value for key, value in body.items() if key != "policy"},
                "dispatchMode": "Resident",
            }
            return {"code": 200, "data": {"task": self.existing, "created": False, "updated": True}}
        if url.endswith("/report/instance"):
            return {"accepted": True, "eventId": body["eventId"]}
        raise AssertionError(url)


def declaration() -> HeistTaskDeclaration:
    return HeistTaskDeclaration(
        heist_name="GreetingDragonKing",
        heist_code="greeting-dragon-king",
        image_address="red://b-serverwolf:5477/root@hypha/mnt/demo.py",
    )


def test_register_task_creates_python_mini_task():
    async def run():
        transport = RegistrationTransport()
        client = ManhattanClient("http://manhattan.test", transport=transport)
        result = await client.register_task(IDENTITY, declaration())

        assert result.created is True
        assert result.updated is False
        assert result.task.scale == "py_mini"
        assert result.task.exec_arch == "PY_ARTIFACT"
        assert transport.posts[0][0].endswith("/task/resident/register")
        assert transport.posts[0][1]["policy"] == "ignore"

    asyncio.run(run())


def test_register_task_ignore_preserves_remote_metadata():
    async def run():
        existing = {
            "guid": "019e62b9-62c0-7e08-a9a7-f2df92900007",
            "name": "GreetingDragonKing",
            "heistCode": "remote-code",
            "kernelObjectGuid": IDENTITY.service_guid,
            "dispatchMode": "Resident",
            "scale": "py_mini",
            "execArch": "PY_ARTIFACT",
            "enable": 1,
        }
        transport = RegistrationTransport(existing)
        client = ManhattanClient("http://manhattan.test", transport=transport)
        result = await client.register_task(IDENTITY, declaration(), policy="ignore")

        assert result.created is False
        assert result.updated is False
        assert result.task.heist_code == "remote-code"
        assert transport.posts[0][0].endswith("/task/resident/register")

    asyncio.run(run())


def test_register_task_upsert_updates_existing_metadata():
    async def run():
        existing = {
            "guid": "019e62b9-62c0-7e08-a9a7-f2df92900007",
            "name": "GreetingDragonKing",
            "heistCode": "old-code",
            "kernelObjectGuid": IDENTITY.service_guid,
            "dispatchMode": "Resident",
            "scale": "py_mini",
            "execArch": "PY_ARTIFACT",
            "enable": 1,
        }
        transport = RegistrationTransport(existing)
        client = ManhattanClient("http://manhattan.test", transport=transport)
        result = await client.register_task(IDENTITY, declaration(), policy="upsert")

        assert result.updated is True
        assert result.task.heist_code == "greeting-dragon-king"
        assert transport.posts[0][0].endswith("/task/resident/register")
        assert transport.posts[0][1]["policy"] == "upsert"

    asyncio.run(run())


def test_python_heist_rejects_magnitude():
    async def run():
        client = ManhattanClient("http://manhattan.test", transport=RegistrationTransport())
        with pytest.raises(ValueError, match="py_mini"):
            await client.register_task(
                IDENTITY,
                HeistTaskDeclaration(
                    heist_name="WrongScale",
                    heist_code="wrong-scale",
                    scale="magnitude",
                ),
            )

    asyncio.run(run())


def test_instance_heartbeat_uses_standard_running_status():
    async def run():
        transport = RegistrationTransport()
        client = ManhattanClient("http://manhattan.test", transport=transport)
        task = (await client.register_task(IDENTITY, declaration())).task
        await client.heartbeat(IDENTITY, task, "019e62b9-62c0-7e08-a9a7-f2df92900008", "GreetingDragonKing-1")

        report = transport.posts[-1][1]
        assert report["status"] == HeistInstanceStatus.RUNNING
        assert report["heistTaskGuid"] == task.task_guid

    asyncio.run(run())
