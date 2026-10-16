from dataclasses import dataclass
from datetime import datetime
from typing import Any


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
