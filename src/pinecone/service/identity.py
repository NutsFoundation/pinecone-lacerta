from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ServiceIdentity:
    service_guid: str
    runtime_guid: str
    service_name: str

    def __post_init__(self) -> None:
        if not self.service_guid.strip():
            raise ValueError("service_guid is required")
        if not self.runtime_guid.strip():
            raise ValueError("runtime_guid is required")
        if not self.service_name.strip():
            raise ValueError("service_name is required")


class ServiceIdentityProvider(Protocol):
    def identity(self) -> ServiceIdentity:
        raise NotImplementedError
