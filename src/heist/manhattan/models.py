from dataclasses import dataclass, field
from types import MappingProxyType
from collections.abc import Mapping
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class HeistDispatchRequest:
    heist_task_guid: str
    processor_identifier: str | None = None
    affinity_processor: str | None = None
    startup_args: Mapping[str, str] = field(default_factory=dict)
    request_id: str | None = None

    def __post_init__(self) -> None:
        for field in ("heist_task_guid", "processor_identifier", "affinity_processor", "request_id"):
            value = getattr(self, field)
            if value is not None and not isinstance(value, str):
                raise ValueError(f"{field} must be a string or null")
            normalized = value.strip() if value is not None else ""
            if field == "heist_task_guid" and not normalized:
                raise ValueError("heist_task_guid is required")
            if len(normalized) > 128:
                raise ValueError(f"{field} must be at most 128 characters")
            if any(ord(character) < 32 for character in normalized):
                raise ValueError(f"{field} must not contain control characters")
            object.__setattr__(self, field, normalized or None)
        if not isinstance(self.startup_args, Mapping) or len(self.startup_args) > 32:
            raise ValueError("startup_args must be a mapping with at most 32 arguments")
        if any(not isinstance(value, str) or len(value) > 16384 or any(ord(c) < 32 for c in value)
               for pair in self.startup_args.items() for value in pair):
            raise ValueError("startup_args must be bounded strings without control characters")
        if any(not key or len(key) > 128 for key in self.startup_args):
            raise ValueError("startup_args keys must contain 1 to 128 characters")
        if sum(len(key) + len(value) for key, value in self.startup_args.items()) > 32768:
            raise ValueError("startup_args must be at most 32768 characters in total")
        object.__setattr__(self, "startup_args", MappingProxyType(dict(self.startup_args)))

    def to_dict(self) -> dict[str, Any]:
        body = {"heistTaskGuid": self.heist_task_guid}
        if self.processor_identifier is not None:
            body["processorIdentifier"] = self.processor_identifier
        if self.affinity_processor is not None:
            body["affinityProcessor"] = self.affinity_processor
        if self.startup_args:
            body["startupArgs"] = dict(self.startup_args)
        if self.request_id is not None:
            body["requestId"] = self.request_id
        return body


@dataclass(frozen=True)
class HeistDispatchResult:
    accepted: bool
    message: str = ""
    processor_identifier: str | None = None
    client_id: int | None = None
    process_id: str | None = None
    heist_name: str | None = None
    image_address: str | None = None
    instance_guid: str | None = None
    ins_root_guid: str | None = None
    admission_id: str | None = None
    admission_state: str | None = None

    @classmethod
    def from_dict(cls, body: dict[str, Any]) -> "HeistDispatchResult":
        if not isinstance(body, dict) or type(body.get("accepted")) is not bool:
            raise RuntimeError("Manhattan dispatch response must contain a boolean accepted field")
        strings = {}
        for field, wire_name in (
            ("message", "message"), ("processor_identifier", "processorIdentifier"),
            ("process_id", "processId"), ("heist_name", "heistName"),
            ("image_address", "imageAddress"), ("instance_guid", "instanceGuid"),
            ("ins_root_guid", "insRootGuid"),
            ("admission_id", "admissionId"), ("admission_state", "admissionState"),
        ):
            value = body.get(wire_name)
            if value is not None and not isinstance(value, str):
                raise RuntimeError(f"Manhattan dispatch response {wire_name} must be a string or null")
            strings[field] = value if field == "message" or value is None else value.strip() or None
        strings["message"] = strings["message"] or ""
        client_id = body.get("clientId")
        if client_id is not None and type(client_id) is not int:
            raise RuntimeError("Manhattan dispatch response clientId must be an integer or null")
        return cls(accepted=body["accepted"], client_id=client_id, **strings)


@dataclass(frozen=True)
class HeistTask:
    task_guid: str
    heist_name: str
    heist_code: str
    service_guid: str
    dispatch_mode: str
    enable: bool
    description: str = ""
    scale: str = ""
    exec_arch: str = ""
    image_address: str = ""
    schema: Any = None
    update_time: str | None = None

    @classmethod
    def from_dict(cls, body: dict[str, Any]) -> "HeistTask":
        return cls(
            task_guid=str(body.get("taskGuid") or "").strip(),
            heist_name=str(body.get("heistName") or body.get("name") or "").strip(),
            heist_code=str(body.get("heistCode") or "").strip(),
            service_guid=str(body.get("serviceGuid") or body.get("kernelObjectGuid") or "").strip(),
            dispatch_mode=str(body.get("dispatchMode") or "").strip(),
            enable=bool(int(body.get("enable", 0))),
            description=str(body.get("description") or ""),
            scale=str(body.get("scale") or "").strip(),
            exec_arch=str(body.get("execArch") or "").strip(),
            image_address=str(body.get("imageAddress") or "").strip(),
            schema=body.get("schema"),
            update_time=body.get("updateTime"),
        )


@dataclass(frozen=True)
class HeistTaskPage:
    total: int
    records: tuple[HeistTask, ...]


@dataclass(frozen=True)
class HeistTaskDeclaration:
    """Host-owned task metadata submitted to Manhattan."""

    heist_name: str
    heist_code: str
    dispatch_mode: str = "Resident"
    scale: str = "py_mini"
    exec_arch: str = "PY_ARTIFACT"
    image_address: str = ""
    description: str = ""
    enable: bool = True
    schema: Any = None

    def to_dict(self, service_guid: str) -> dict[str, Any]:
        return {
            "name": self.heist_name,
            "heistCode": self.heist_code,
            "scale": self.scale,
            "execArch": self.exec_arch,
            "serviceGuid": service_guid,
            "kernelObjectGuid": service_guid,
            "objectType": "Service",
            "dispatchMode": self.dispatch_mode,
            "imageAddress": self.image_address or None,
            "description": self.description,
            "dryRun": 0,
            "enable": 1 if self.enable else 0,
        }


@dataclass(frozen=True)
class HeistRegistration:
    task: HeistTask
    created: bool
    updated: bool


class HeistInstanceStatus:
    REGISTERED = "Registered"
    PENDING = "Pending"
    RUNNING = "Running"
    FINISHED = "Finished"
    FAILED = "Failed"
    KILLED = "Killed"
    LOST = "Lost"


@dataclass(frozen=True)
class ResidentHandle:
    task_guid: str
    heist_name: str
    ins_root_guid: str
    instance_name: str


@dataclass(frozen=True)
class ResidentSynchronization:
    discovered: int
    reported: tuple[str, ...]
    missing: tuple[str, ...]
    disabled: tuple[str, ...]


def instance_name(heist_name: str, now: datetime) -> str:
    return f"{heist_name}-{now.strftime('%Y_%m_%d_%H_%M_%S')}"


# Kept as a type alias while callers migrate to the standard HeistTask name.
ResidentTask = HeistTask
ResidentTaskPage = HeistTaskPage
