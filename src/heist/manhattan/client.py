from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

from heist.manhattan.models import (
    HeistDispatchRequest,
    HeistDispatchResult,
    HeistInstanceStatus,
    HeistRegistration,
    HeistTask,
    HeistTaskDeclaration,
    HeistTaskPage,
    ResidentTask,
    ResidentTaskPage,
)
from heist.manhattan.transport import JsonTransport, UrllibJsonTransport
from heist.manhattan.schemes import SchemeClientOperations
from pinecone.service.identity import ServiceIdentity
from pinecone.util.guid import GuidAllocator, UUIDV7GuidAllocator


class HeistDispatchRejectedError(RuntimeError):
    """The dispatch endpoint explicitly rejected the request."""


class ManhattanClient(SchemeClientOperations):
    def __init__(
        self,
        endpoint_root: str,
        transport: JsonTransport | None = None,
        guid_allocator: GuidAllocator | None = None,
    ) -> None:
        root = str(endpoint_root or "").strip().rstrip("/")
        if not root:
            raise ValueError("endpoint_root is required")
        self.endpoint_root = root
        self.transport = transport or UrllibJsonTransport()
        self.guid_allocator = guid_allocator if guid_allocator is not None else UUIDV7GuidAllocator()

    async def dispatch(self, request: HeistDispatchRequest) -> HeistDispatchResult:
        if not isinstance(request, HeistDispatchRequest):
            raise TypeError("request must be a HeistDispatchRequest")
        payload = await self.transport.post(
            f"{self.endpoint_root}/api/manhattan/heist/sdk/dispatch", request.to_dict(),
        )
        try:
            data = self._unwrap(payload)
        except RuntimeError as exc:
            raise HeistDispatchRejectedError(str(exc)) from exc
        return HeistDispatchResult.from_dict(data)

    async def register_task(
        self,
        identity: ServiceIdentity,
        declaration: HeistTaskDeclaration,
        policy: str = "ignore",
    ) -> HeistRegistration:
        self._validate_declaration(declaration)
        policy = self._required(policy, "policy").lower()
        if policy not in {"ignore", "upsert"}:
            raise ValueError("policy must be ignore or upsert")
        if declaration.dispatch_mode.lower() != "resident":
            raise ValueError("Resident registration requires dispatch_mode=Resident")

        body = declaration.to_dict(identity.service_guid)
        body["policy"] = policy
        payload = await self.transport.post(
            f"{self.endpoint_root}/api/v2/heist/task/resident/register",
            body,
        )
        return self._registration_from_payload(payload)

    async def create_resident_task(
        self,
        identity: ServiceIdentity,
        heist_name: str,
        heist_code: str,
        description: str = "",
    ) -> ResidentTask:
        """Register the standard Heist declaration in Resident mode."""
        result = await self.register_task(
            identity,
            HeistTaskDeclaration(
                heist_name=self._required(heist_name, "heist_name"),
                heist_code=self._required(heist_code, "heist_code"),
                description=description,
            ),
        )
        return result.task

    async def find_task_by_name(self, heist_name: str) -> HeistTask | None:
        payload = await self.transport.get(
            f"{self.endpoint_root}/api/v2/heist/task/page",
            {"keyword": self._required(heist_name, "heist_name"), "page": 1, "limit": 500},
        )
        data = self._unwrap(payload)
        if not isinstance(data, dict):
            raise RuntimeError("Manhattan task page is invalid")
        for item in data.get("records") or ():
            task = self._task_from_data(item)
            if task.heist_name == heist_name:
                return task
        return None

    async def pull_resident_task_page(
        self,
        service_guid: str,
        page: int = 1,
        limit: int = 100,
    ) -> ResidentTaskPage:
        if page < 1:
            raise ValueError("page must be >= 1")
        if limit < 1 or limit > 500:
            raise ValueError("limit must be between 1 and 500")
        payload = await self.transport.get(
            f"{self.endpoint_root}/api/manhattan/heist/sdk/tasks/resident",
            {"serviceGuid": self._required(service_guid, "service_guid"), "page": page, "limit": limit},
        )
        data = self._unwrap(payload)
        if not isinstance(data, dict):
            raise RuntimeError("Manhattan resident task page is invalid")
        records = tuple(self._task_from_data(item) for item in data.get("records") or ())
        for task in records:
            self._validate_task(task)
        return ResidentTaskPage(total=int(data.get("total") or 0), records=records)

    async def iter_resident_tasks(
        self,
        service_guid: str,
        page_size: int = 100,
    ) -> AsyncIterator[ResidentTask]:
        page = 1
        seen: set[str] = set()
        while True:
            result = await self.pull_resident_task_page(service_guid, page=page, limit=page_size)
            for task in result.records:
                if task.task_guid in seen:
                    continue
                seen.add(task.task_guid)
                yield task
            if page * page_size >= result.total or not result.records:
                break
            page += 1

    async def report_instance(
        self,
        identity: ServiceIdentity,
        task: HeistTask,
        ins_root_guid: str,
        instance_name: str,
        status: str,
        *,
        image_address: str | None = None,
        exit_code: int | None = None,
        error_status: str | None = None,
        error_message: str | None = None,
        event_time: datetime | None = None,
    ) -> None:
        event_id = str(self.guid_allocator.next_guid())
        body = {
            "eventId": event_id,
            "insRootGuid": self._required(ins_root_guid, "ins_root_guid"),
            "heistTaskGuid": self._required(task.task_guid, "task_guid"),
            "serviceGuid": identity.service_guid,
            "runtimeGuid": identity.runtime_guid,
            "heistName": task.heist_name,
            "instanceName": self._required(instance_name, "instance_name"),
            "hierarchy": "Master",
            "status": self._required(status, "status"),
            "eventTime": (event_time or datetime.now()).strftime("%Y-%m-%d %H:%M:%S"),
        }
        if image_address or task.image_address:
            body["imageAddress"] = image_address or task.image_address
        if exit_code is not None:
            body["latestExitCode"] = exit_code
        if error_status is not None:
            body["latestErrorStatus"] = error_status
        if error_message is not None:
            body["latestErrorMessage"] = error_message
        payload = await self.transport.post(
            f"{self.endpoint_root}/api/manhattan/heist/gram/report/instance", body,
        )
        if not isinstance(payload, dict) or payload.get("accepted") is not True:
            raise RuntimeError(f"Manhattan rejected instance report: {payload}")

    async def heartbeat(
        self,
        identity: ServiceIdentity,
        task: HeistTask,
        ins_root_guid: str,
        instance_name: str,
    ) -> None:
        await self.report_instance(
            identity, task, ins_root_guid, instance_name, HeistInstanceStatus.RUNNING,
        )

    async def start_instance_root(
        self,
        identity: ServiceIdentity,
        heist_name: str,
    ) -> str:
        event_id = str(self.guid_allocator.next_guid())
        payload = await self.transport.post(
            f"{self.endpoint_root}/api/manhattan/heist/gram/registry/instance-root/start",
            {
                "eventId": event_id,
                "serviceGuid": identity.service_guid,
                "runtimeGuid": identity.runtime_guid,
                "heistName": self._required(heist_name, "heist_name"),
                "gramName": "ZeusHeistotron",
                "gramMode": "Service",
            },
        )
        if not isinstance(payload, dict) or payload.get("accepted") is not True:
            raise RuntimeError(f"Manhattan rejected instance root: {payload}")
        return self._required(payload.get("insRootGuid"), "insRootGuid")

    async def report_registered(
        self,
        identity: ServiceIdentity,
        task: ResidentTask,
        ins_root_guid: str,
        instance_name: str,
    ) -> None:
        await self.report_instance(
            identity,
            task,
            ins_root_guid,
            instance_name,
            HeistInstanceStatus.REGISTERED,
        )

    def _unwrap(self, payload: Any) -> Any:
        if not isinstance(payload, dict):
            return payload
        if payload.get("success") is False:
            raise RuntimeError(str(payload.get("message") or payload.get("msg") or "Manhattan request failed"))
        code = payload.get("code")
        if code is not None and code not in (0, 200, 20000, "0", "200", "20000"):
            raise RuntimeError(str(payload.get("message") or payload.get("msg") or f"Manhattan code={code}"))
        return payload.get("data") if "data" in payload else payload

    def _validate_task(self, task: HeistTask) -> None:
        self._required(task.task_guid, "taskGuid")
        self._required(task.heist_name, "heistName")
        if task.dispatch_mode.lower() not in {"resident", "ephemeral"}:
            raise RuntimeError(f"Unexpected dispatchMode for task {task.task_guid}: {task.dispatch_mode}")

    def _validate_declaration(self, declaration: HeistTaskDeclaration) -> None:
        self._required(declaration.heist_name, "heist_name")
        self._required(declaration.heist_code, "heist_code")
        if declaration.scale.lower() != "py_mini":
            raise ValueError("Python Heist only supports scale=py_mini")
        if declaration.exec_arch.upper() not in {"PY_ARTIFACT", "SCRIPT"}:
            raise ValueError("Python Heist only supports PY_ARTIFACT or SCRIPT")
        if declaration.dispatch_mode.lower() not in {"resident", "ephemeral"}:
            raise ValueError("dispatch_mode must be Resident or Ephemeral")

    def _task_from_payload(self, payload: Any, message: str) -> HeistTask:
        data = self._unwrap(payload)
        if not isinstance(data, dict):
            raise RuntimeError(message)
        return self._task_from_data({
            **data,
            "taskGuid": data.get("taskGuid") or data.get("guid"),
            "heistName": data.get("heistName") or data.get("name"),
            "serviceGuid": data.get("serviceGuid") or data.get("kernelObjectGuid"),
        })

    def _registration_from_payload(self, payload: Any) -> HeistRegistration:
        data = self._unwrap(payload)
        if not isinstance(data, dict):
            raise RuntimeError("Manhattan resident registration response is invalid")
        task_data = data.get("task")
        if not isinstance(task_data, dict):
            raise RuntimeError("Manhattan resident registration response has no task payload")
        task = self._task_from_data(task_data)
        self._validate_task(task)
        return HeistRegistration(
            task,
            created=bool(data.get("created")),
            updated=bool(data.get("updated")),
        )

    def _task_from_data(self, data: dict[str, Any]) -> HeistTask:
        return HeistTask.from_dict({
            **data,
            "taskGuid": data.get("taskGuid") or data.get("guid"),
            "heistName": data.get("heistName") or data.get("name"),
            "serviceGuid": data.get("serviceGuid") or data.get("kernelObjectGuid"),
        })

    def _required(self, value: Any, field: str) -> str:
        normalized = str(value or "").strip()
        if not normalized:
            raise ValueError(f"{field} is required")
        return normalized
