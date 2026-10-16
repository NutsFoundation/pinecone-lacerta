from collections.abc import Mapping
from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any
from uuid import UUID

import json5

from odin.proc.config import GrpcControlConfig
from pinecone.util.guid import GuidAllocator, GuidAllocator64


@dataclass(frozen=True)
class TracerConfig:
    console_trace: bool = True
    info_path: Path | None = None
    error_path: Path | None = None


@dataclass(frozen=True)
class ProcessorConfig:
    node_name: str
    control: GrpcControlConfig
    tracer: TracerConfig
    join_timeout_seconds: float = 10

    @classmethod
    def from_file(
        cls, path: str | Path, *, guid_allocator: GuidAllocator, guid_allocator64: GuidAllocator64,
    ) -> "ProcessorConfig":
        source = Path(path).resolve()
        try:
            document = json5.loads(source.read_text(encoding="utf-8"), allow_duplicate_keys=False)
            return cls.from_mapping(
                document, base_path=source.parent,
                guid_allocator=guid_allocator, guid_allocator64=guid_allocator64,
            )
        except (ValueError, TypeError, OSError) as exc:
            raise ValueError(f"Invalid processor configuration {source}: {exc}") from exc

    @classmethod
    def from_mapping(
        cls, document: Mapping[str, Any], *, base_path: Path,
        guid_allocator: GuidAllocator, guid_allocator64: GuidAllocator64,
    ) -> "ProcessorConfig":
        system = _section(document, "System", required=True)
        odin = _section(system, "Odin", required=True)
        control = _section(odin, "GrpcControl", required=True)
        legionary = _section(odin, "Legionary", required=True)
        for section, field in ((control, "enable"), (legionary, "enable"),
                               (control, "enableHeartbeat"), (legionary, "rejoinOnControlReady")):
            if not _boolean(section, field, True):
                raise ValueError(f"Registration requires {field}=true")
        praetor = _section(odin, "Praetor")
        execution = _section(_section(system, "Proc"), "execution")
        if _boolean(praetor, "enable", False) or _boolean(execution, "enable", False):
            raise ValueError("Praetor and Proc.execution are not implemented; enable must be false")
        node_name = _text(legionary, "nodeName")
        host = _text(control, "host")
        client_path = _text(control, "clientPath")
        port = control.get("port")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("GrpcControl.port must be an integer between 1 and 65535")
        options = {
            "host": host, "port": port, "client_path": client_path,
            "insecure": _boolean(control, "insecure", False),
            "auto_reconnect": _boolean(control, "autoReconnect", True),
            "handshake_timeout_seconds": _positive(control, "handshakeTimeoutMillis", 10000) / 1000,
            "heartbeat_interval_seconds": _positive(control, "heartbeatIntervalMillis", 5000) / 1000,
            "keepalive_time_seconds": _positive(control, "keepAliveTimeSec", 3600),
            "keepalive_timeout_seconds": _positive(control, "keepAliveTimeoutSec", 10),
            "reconnect_initial_seconds": _positive(control, "reconnectInitialMillis", 500) / 1000,
            "reconnect_max_seconds": _positive(control, "reconnectMaxMillis", 5000) / 1000,
            "root_certificates": _certificate(control, "rootCertificatesFile", base_path),
            "private_key": _certificate(control, "privateKeyFile", base_path),
            "certificate_chain": _certificate(control, "certificateChainFile", base_path),
        }
        client_id = control.get("clientId")
        if client_id is not None and (type(client_id) is not int or not -(1 << 63) <= client_id < (1 << 63)):
            raise ValueError("GrpcControl.clientId must be an int64")
        client_guid = control.get("clientGuid")
        if client_guid is not None:
            if not isinstance(client_guid, str):
                raise ValueError("GrpcControl.clientGuid must be a UUID string")
            if client_guid:
                if not UUID(client_guid).int:
                    raise ValueError("GrpcControl.clientGuid must be nonzero")
                client_guid = str(UUID(client_guid))
        tracer = _section(system, "Tracer")
        trace_config = TracerConfig(
            console_trace=_boolean(tracer, "consoleTrace", True),
            info_path=_path(tracer, "infoPath", base_path),
            error_path=_path(tracer, "errorPath", base_path),
        )
        if trace_config.info_path is not None and trace_config.info_path == trace_config.error_path:
            raise ValueError("Tracer.infoPath and errorPath must be different")
        join_timeout = _positive(legionary, "joinTimeoutMillis", 10000) / 1000
        return cls(
            node_name=node_name,
            control=GrpcControlConfig(
                **options,
                client_id=client_id if client_id is not None and client_id > 0 else guid_allocator64.next_guid_i64(),
                client_guid=client_guid or str(guid_allocator.next_guid()),
            ),
            tracer=trace_config, join_timeout_seconds=join_timeout,
        )


def _section(document: Mapping[str, Any], key: str, *, required: bool = False) -> Mapping[str, Any]:
    if not isinstance(document, Mapping):
        raise ValueError("Configuration sections must be objects")
    if required and key not in document:
        raise ValueError(f"Missing configuration section: {key}")
    result = document.get(key, {})
    if not isinstance(result, Mapping):
        raise ValueError(f"Configuration section {key} must be an object")
    return result


def _boolean(section: Mapping[str, Any], key: str, default: bool) -> bool:
    value = section.get(key, default)
    if type(value) is not bool:
        raise ValueError(f"{key} must be a boolean")
    return value


def _text(section: Mapping[str, Any], key: str) -> str:
    value = section.get(key)
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{key} must be a nonblank, unpadded string")
    return value


def _positive(section: Mapping[str, Any], key: str, default: float) -> float:
    value = section.get(key, default)
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{key} must be finite and positive")
    return value


def _path(section: Mapping[str, Any], key: str, base_path: Path) -> Path | None:
    if key not in section:
        return None
    return (base_path / _text(section, key)).resolve()


def _certificate(section: Mapping[str, Any], key: str, base_path: Path) -> bytes | None:
    path = _path(section, key, base_path)
    if path is None:
        return None
    data = path.read_bytes()
    if not data:
        raise ValueError(f"{key} must not be empty: {path}")
    return data
