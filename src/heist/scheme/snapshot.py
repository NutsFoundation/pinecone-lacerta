from dataclasses import dataclass
from typing import Any

from heist.scheme.config import LightweightScheme, SchemeValidationError


@dataclass(frozen=True)
class SchemeSnapshot:
    task_guid: str
    scheme_guid: str
    config: LightweightScheme
    version: int | None = None

    def __post_init__(self) -> None:
        if (not isinstance(self.task_guid, str) or not self.task_guid.strip()
                or not isinstance(self.scheme_guid, str) or not self.scheme_guid.strip()
                or not isinstance(self.config, LightweightScheme)):
            raise SchemeValidationError("Scheme snapshot requires task, scheme and validated config")
        if self.version is not None and (type(self.version) is not int or self.version < 1):
            raise SchemeValidationError("Scheme version must be a positive integer")

    def to_dict(self) -> dict[str, Any]:
        return {"task_guid": self.task_guid, "scheme_guid": self.scheme_guid,
                "version": self.version, "config": self.config.to_dict()}

    @classmethod
    def from_dict(cls, body: dict[str, Any]) -> "SchemeSnapshot":
        if not isinstance(body, dict):
            raise SchemeValidationError("Scheme snapshot must be an object")
        return cls(body.get("task_guid"), body.get("scheme_guid"),
                   LightweightScheme.from_mapping(body.get("config")), body.get("version"))

    def http_client(self):
        from heist.scheme.http import SchemeHttpClient
        return SchemeHttpClient(self.config)
