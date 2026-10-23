from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class HeistTaskScheme:
    task_guid: str
    scheme_guid: str
    scheme_file: str
    heist_name: str = ""
    heist_code: str = ""
    script_type: str | None = None
    image_address: str | None = None
    local_tissue_file_name: str | None = None
    tissue_scan_roots: str | None = None
    lifecycle_mode: str | None = None

    @classmethod
    def from_dict(cls, body: dict[str, Any]) -> "HeistTaskScheme":
        values = {}
        for name, key in (("task_guid", "taskGuid"), ("scheme_guid", "schemeGuid"),
                          ("scheme_file", "schemeFile"), ("heist_name", "heistName"),
                          ("heist_code", "heistCode"), ("script_type", "scriptType"),
                          ("image_address", "imageAddress"), ("local_tissue_file_name", "localTissueFileName"),
                          ("tissue_scan_roots", "tissueScanRoots"), ("lifecycle_mode", "lifecycleMode")):
            value = body.get(key)
            if name in {"task_guid", "scheme_guid", "scheme_file"} and (not isinstance(value, str) or not value.strip()):
                raise RuntimeError(f"Manhattan task scheme {key} is required")
            if value is not None and not isinstance(value, str):
                raise RuntimeError(f"Manhattan task scheme {key} must be a string")
            values[name] = value or ("" if name in {"heist_name", "heist_code"} else None)
        return cls(**values)
