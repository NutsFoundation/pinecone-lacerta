from dataclasses import dataclass
import math
from uuid import UUID

import grpc
from grpc import aio


@dataclass(frozen=True)
class GrpcControlConfig:
    host: str
    port: int
    client_id: int
    client_guid: str
    client_path: str
    insecure: bool = False
    root_certificates: bytes | None = None
    private_key: bytes | None = None
    certificate_chain: bytes | None = None
    handshake_timeout_seconds: float = 10
    heartbeat_interval_seconds: float = 5
    keepalive_time_seconds: float = 3600
    keepalive_timeout_seconds: float = 10
    reconnect_initial_seconds: float = 0.5
    reconnect_max_seconds: float = 5
    auto_reconnect: bool = True

    def __post_init__(self) -> None:
        if type(self.insecure) is not bool or type(self.auto_reconnect) is not bool:
            raise ValueError("insecure and auto_reconnect must be booleans")
        if not self.host or self.host != self.host.strip() or "/" in self.host:
            raise ValueError("Odin control host must be an explicit hostname or IP address")
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("Odin control port must be between 1 and 65535")
        if type(self.client_id) is not int or not 0 < self.client_id < 2**63:
            raise ValueError("Odin control client_id must be a positive int64")
        if not isinstance(self.client_guid, str) or not UUID(self.client_guid).int:
            raise ValueError("Odin control client_guid must be a nonzero UUID")
        if not self.client_path.strip():
            raise ValueError("Odin control client_path is required")
        if bool(self.private_key) != bool(self.certificate_chain):
            raise ValueError("TLS private_key and certificate_chain must be provided together")
        if self.insecure and any((self.root_certificates, self.private_key, self.certificate_chain)):
            raise ValueError("TLS credentials cannot be used with insecure=True")
        for name, value in (
            ("handshake_timeout_seconds", self.handshake_timeout_seconds),
            ("heartbeat_interval_seconds", self.heartbeat_interval_seconds),
            ("keepalive_time_seconds", self.keepalive_time_seconds),
            ("keepalive_timeout_seconds", self.keepalive_timeout_seconds),
            ("reconnect_initial_seconds", self.reconnect_initial_seconds),
            ("reconnect_max_seconds", self.reconnect_max_seconds),
        ):
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"Odin control {name} must be finite and positive")
        if self.reconnect_max_seconds < self.reconnect_initial_seconds:
            raise ValueError("reconnect_max_seconds must be >= reconnect_initial_seconds")

    def open_channel(self) -> aio.Channel:
        host = self.host
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        target = f"{host}:{self.port}"
        options = (
            ("grpc.keepalive_time_ms", int(self.keepalive_time_seconds * 1000)),
            ("grpc.keepalive_timeout_ms", int(self.keepalive_timeout_seconds * 1000)),
        )
        if self.insecure:
            return aio.insecure_channel(target, options=options)
        credentials = grpc.ssl_channel_credentials(
            self.root_certificates, self.private_key, self.certificate_chain,
        )
        return aio.secure_channel(target, credentials, options=options)
