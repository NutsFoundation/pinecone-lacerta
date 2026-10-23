"""Scheme management through the existing Manhattan Console and SDK routes."""

from copy import deepcopy
from typing import Any
from urllib.parse import quote

from heist.manhattan.scheme_models import HeistTaskScheme


def validate_task_info(data: dict, task_guid: str) -> dict:
    if not isinstance(data, dict) or data.get("guid") != task_guid:
        raise RuntimeError("Manhattan task response guid does not match the requested task")
    if "appliedSchemeGuid" not in data or (data["appliedSchemeGuid"] is not None
                                           and not isinstance(data["appliedSchemeGuid"], str)):
        raise RuntimeError("Manhattan task response must contain nullable string appliedSchemeGuid")
    return data


class SchemeClientOperations:
    async def list_schemes(self, page: int = 1, limit: int = 20, keyword: str = "") -> dict:
        if type(page) is not int or page < 1 or type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("page must be >= 1 and limit between 1 and 500")
        return self._scheme_object(await self.transport.get(
            f"{self.endpoint_root}/api/v2/heist/scheme/page",
            {"page": page, "limit": limit, "keyword": keyword},
        ), "scheme page")

    async def get_scheme(self, guid: str) -> dict:
        guid = self._required(guid, "scheme_guid")
        data = self._scheme_object(await self.transport.get(
            f"{self.endpoint_root}/api/v2/heist/scheme/get-by-guid",
            {"guid": guid},
        ), "scheme")
        if data.get("guid") != guid:
            raise RuntimeError("Manhattan scheme response guid does not match the requested scheme")
        return data

    async def create_scheme(self, body: dict[str, Any]) -> dict:
        if not isinstance(body, dict):
            raise TypeError("scheme body must be a dict")
        data = deepcopy(body)
        guid = self._required(data.get("guid") or str(self.guid_allocator.next_guid()), "scheme_guid")
        data["guid"] = guid
        for key, value in (("version", 1), ("versionStatus", "Draft"), ("latest", 1), ("hookScriptEnable", 0)):
            if data.get(key) is None:
                data[key] = value
        self._unwrap(await self.transport.post(f"{self.endpoint_root}/api/v2/heist/scheme/create", data))
        return await self.get_scheme(guid)

    async def update_scheme(self, guid: str, body: dict[str, Any]) -> dict:
        if not isinstance(body, dict):
            raise TypeError("scheme body must be a dict")
        guid = self._required(guid, "scheme_guid")
        if body.get("guid") not in (None, guid):
            raise ValueError("scheme body guid does not match the requested scheme")
        await self.get_scheme(guid)
        data = {**deepcopy(body), "guid": guid}
        self._unwrap(await self.transport.post(f"{self.endpoint_root}/api/v2/heist/scheme/update", data))
        return await self.get_scheme(guid)

    async def scheme_references(self, guid: str) -> dict:
        return self._scheme_object(await self.transport.get(
            f"{self.endpoint_root}/api/v2/heist/scheme/reference-check",
            {"guid": self._required(guid, "scheme_guid")},
        ), "scheme references")

    async def get_task_info(self, task_guid: str) -> dict:
        task_guid = self._required(task_guid, "task_guid")
        data = self._scheme_object(await self.transport.get(
            f"{self.endpoint_root}/api/v2/heist/task/get-by-guid",
            {"guid": task_guid},
        ), "task")
        return validate_task_info(data, task_guid)

    async def bind_task_scheme(self, task_guid: str, scheme_guid: str) -> dict:
        task_guid = self._required(task_guid, "task_guid")
        if not isinstance(scheme_guid, str):
            raise TypeError("scheme_guid must be a string; use an empty string to unbind")
        scheme_guid = scheme_guid.strip()
        await self.get_task_info(task_guid)
        data = {"guid": task_guid, "appliedSchemeGuid": scheme_guid}
        if scheme_guid:
            scheme = await self.get_scheme(scheme_guid)
            version = scheme.get("version")
            if type(version) is not int or version < 1:
                raise ValueError("Bound scheme must have a positive integer version")
            data["schemeVersionSnap"] = version
        # Sparse updates preserve concurrent edits to the task's execution settings.
        self._unwrap(await self.transport.post(f"{self.endpoint_root}/api/v2/heist/task/update", data))
        return await self.get_task_info(task_guid)

    async def get_task_scheme(self, task_guid: str) -> HeistTaskScheme:
        task_guid = self._required(task_guid, "task_guid")
        data = self._scheme_object(await self.transport.get(
            f"{self.endpoint_root}/api/manhattan/heist/sdk/tasks/{quote(task_guid, safe='')}/scheme",
        ), "task scheme")
        return HeistTaskScheme.from_dict(data)

    def _scheme_object(self, payload: Any, name: str) -> dict:
        data = self._unwrap(payload)
        if data is None:
            raise LookupError(f"Manhattan {name} was not found")
        if not isinstance(data, dict):
            raise RuntimeError(f"Manhattan {name} response must be an object")
        return deepcopy(data)
