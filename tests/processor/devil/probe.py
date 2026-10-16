import asyncio
from collections.abc import Callable
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, ProxyHandler, Request


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


class ShadowProbe:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    async def request(self, path: str, *, params=None, payload=None, method="GET"):
        return await asyncio.to_thread(self._request, path, params, payload, method)

    def _request(self, path, params, payload, method):
        url = self.base_url + path + ("?" + urlencode(params) if params else "")
        request = Request(url, method=method, headers={"Content-Type": "application/json"},
                          data=json.dumps(payload).encode("utf-8") if payload is not None else None)
        try:
            with build_opener(ProxyHandler({})).open(request, timeout=5) as response:
                require(response.status == 200, f"HTTP {response.status}: {path}")
                document = json.load(response)
        except HTTPError as exc:
            raise RuntimeError(f"HTTP {exc.code}: {path}: {exc.read(2048).decode('utf-8', errors='replace')}") from exc
        require(document.get("success") is True and document.get("code") == 200,
                f"Unsuccessful API response for {path}: {document}")
        return document.get("data")

    async def processors(self, name: str) -> list[dict]:
        page = await self.request("/api/v2/task/processors", params={"keyword": name, "page": 1, "limit": 100})
        require(isinstance(page, dict) and isinstance(page.get("records"), list), "Invalid processor page")
        require(page["total"] <= 100, "Processor query truncated; cannot verify uniqueness")
        return [row for row in page["records"] if row["processorName"] == name]

    async def create_fixture(self, name: str, template_name: str) -> str:
        require(not await self.processors(name), f"Refusing to reuse existing fixture: {name}")
        templates = await self.processors(template_name)
        require(len(templates) == 1, f"Expected one configured template processor: {template_name}")
        template = await self.request("/api/v2/task/processor/detail",
                                      params={"processorGuid": templates[0]["processorGuid"]})
        payload = {key: template[key] for key in (
            "clusterPath", "clusterName", "priority", "queueMaxCapacity",
            "queueMinCapacity", "queueRuntimeInstanceCapacity",
        )}
        payload.update(processorName=name, queueName=name, local=False, exclusive=True, enable=1,
                       execCaps=json.dumps(["PY_ARTIFACT", "SCRIPT"]),
                       extraMetadata=json.dumps({"testOwner": "pinecone-lacerta-processor-devil"}))
        await self.request("/api/v2/task/processor/create", method="POST", payload=payload)
        rows = await self.processors(name)
        require(len(rows) == 1, f"Fixture was not persisted exactly once: {rows}")
        return rows[0]["processorGuid"]

    async def snapshot(self, name: str, guid: str, client_id: int) -> dict:
        rows = await self.processors(name)
        require(len(rows) == 1 and rows[0]["processorGuid"] == guid,
                f"Processor identity changed or duplicated: {rows}")
        connections = await self.request(f"/api/v2/task/rpc/clients/{client_id}/connections",
                                         params={"transport": "Grpc", "page": 1, "limit": 100})
        require(connections["total"] <= 100, "Connection query truncated")
        return {"processor": rows[0], "connections": connections["records"]}

    async def persisted(self, name: str, guid: str) -> dict:
        # This endpoint reads the mapper directly, independent of the runtime registry.
        records = await self.request("/api/v2/task/processor/list")
        matches = [row for row in records if row["name"] == name]
        require(len(matches) == 1 and matches[0]["guid"] == guid, f"Persisted identity mismatch: {matches}")
        detail = await self.request("/api/v2/task/processor/detail", params={"processorGuid": guid})
        require(detail["exclusive"] is True and detail["enable"] is True, "Fixture policy changed")
        require(all(detail[key] == 0 for key in ("runningTaskCount", "waitingTaskCount", "totalTaskCount")),
                f"Unexpected tasks on registration-only processor: {detail}")
        return {"record": matches[0], "detail": detail}

    async def delete_fixture(self, name: str, guid: str) -> None:
        await self.persisted(name, guid)
        await self.request("/api/v2/task/processor/delete", method="POST", params={"processorGuid": guid})
        records = await self.request("/api/v2/task/processor/list")
        require(not any(row["guid"] == guid for row in records), "Owned fixture was not deleted")


def online(snapshot: dict, client_id: int) -> bool:
    row = snapshot["processor"]
    sessions = snapshot["connections"]
    return (row["rpcReadyStatus"] == "Running" and row["transport"] == "Grpc"
            and int(row["controlClientId"]) == client_id and row["sessionCount"] == 1
            and len(sessions) == 1 and sessions[0]["active"] is True)


def offline(snapshot: dict) -> bool:
    return (snapshot["processor"]["rpcReadyStatus"] == "Offline"
            and snapshot["processor"]["sessionCount"] == 0
            and not any(row["active"] for row in snapshot["connections"]))


async def wait_until(label: str, read: Callable, predicate: Callable, *, timeout: float, check: Callable) -> object:
    deadline = asyncio.get_running_loop().time() + timeout
    last = None
    while True:
        check()
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise TimeoutError(f"{label} timed out after {timeout}s; last={last}")
        last = await asyncio.wait_for(read(), remaining)
        if predicate(last):
            return last
        await asyncio.sleep(min(0.2, max(0, deadline - asyncio.get_running_loop().time())))
