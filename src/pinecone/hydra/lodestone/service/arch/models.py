from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ServiceEndpoint:
    """Endpoint data accepted by RedQueen; empty values are valid for non-network hosts."""

    protocol: str = ""
    host: str = ""
    port: int = 0
    path: str = ""
    address: str = ""


@dataclass(frozen=True)
class ServiceDeclaration:
    path: str
    name: str = ""
    type: str = "SERVICE"
    display_name: str = ""
    description: str = ""
    primary_impl_lang: str = "Python"
    service_type: str = "SERVICE"
    scenario: str = ""
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        path = self.path.strip()
        if not path.startswith("/") or path == "/":
            raise ValueError("service path must be an absolute non-root path")
        if any(not part for part in path.strip("/").split("/")):
            raise ValueError("service path cannot contain empty segments")
        object.__setattr__(self, "path", path.rstrip("/"))
        if not self.name:
            object.__setattr__(self, "name", path.rsplit("/", 1)[-1])


@dataclass(frozen=True)
class ServiceMeta:
    guid: str
    name: str = ""
    full_name: str = ""
    type: str = ""
    service_type: str = ""
    display_name: str = ""
    description: str = ""
    primary_impl_lang: str = ""


@dataclass(frozen=True)
class ServiceInstance:
    instance_guid: str
    service_guid: str
    session_guid: str
    status: str
    register_time_millis: int = 0
    expire_time_millis: int = 0


@dataclass(frozen=True)
class ServiceRegistration:
    service_guid: str
    instance_guid: str
    session_guid: str
    status: str
    register_time_millis: int = 0
    expire_time_millis: int = 0
