from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import socket


NETWORK_METADATA_VERSION = 1


@dataclass(frozen=True)
class NetworkEndpoint:
    protocol: str
    host: str
    port: int
    role: str = ""
    path: str = ""
    address: str = ""

    @classmethod
    def create(
        cls,
        protocol: str,
        host: str,
        port: int,
        *,
        role: str = "",
        path: str = "",
    ) -> NetworkEndpoint:
        normalized_path = path.strip()
        if normalized_path and not normalized_path.startswith("/"):
            normalized_path = "/" + normalized_path
        address = ""
        if protocol.strip() and host.strip() and port > 0:
            address = f"{protocol.strip().lower()}://{host.strip()}:{port}{normalized_path}"
        return cls(
            protocol=protocol,
            host=host,
            port=port,
            role=role,
            path=normalized_path,
            address=address,
        )

    def to_metadata(self) -> dict[str, object]:
        value: dict[str, object] = {
            "protocol": self.protocol,
            "host": self.host,
            "port": self.port,
        }
        if self.role:
            value["role"] = self.role
        if self.path:
            value["path"] = self.path
        if self.address:
            value["address"] = self.address
        return value


@dataclass(frozen=True)
class NetworkPort:
    protocol: str
    port: int
    role: str = ""

    def to_metadata(self) -> dict[str, object]:
        value: dict[str, object] = {
            "protocol": self.protocol,
            "port": self.port,
        }
        if self.role:
            value["role"] = self.role
        return value


@dataclass(frozen=True)
class NetworkMetadata:
    version: int = NETWORK_METADATA_VERSION
    lan_ips: tuple[str, ...] = ()
    public_ips: tuple[str, ...] = ()
    domains: tuple[str, ...] = ()
    public_ports: tuple[NetworkPort, ...] = ()
    endpoints: tuple[NetworkEndpoint, ...] = ()

    def to_metadata(self) -> dict[str, object]:
        return {
            "version": self.version or NETWORK_METADATA_VERSION,
            "lanIps": list(self.lan_ips),
            "publicIps": list(self.public_ips),
            "domains": list(self.domains),
            "publicPorts": [port.to_metadata() for port in self.public_ports],
            "endpoints": [endpoint.to_metadata() for endpoint in self.endpoints],
        }

    def with_endpoint(self, endpoint: NetworkEndpoint) -> NetworkMetadata:
        return NetworkMetadata(
            version=self.version or NETWORK_METADATA_VERSION,
            lan_ips=self.lan_ips,
            public_ips=self.public_ips,
            domains=self.domains,
            public_ports=self.public_ports,
            endpoints=self.endpoints + (endpoint,),
        )

    @classmethod
    def discover(cls, *, advertise_host: str = "") -> NetworkMetadata:
        return discover_local_network(advertise_host=advertise_host)


def discover_local_network(*, advertise_host: str = "") -> NetworkMetadata:
    addresses: set[str] = set()

    # UDP connect selects the local route without sending an application payload.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))
            addresses.add(probe.getsockname()[0])
    except OSError:
        pass

    try:
        for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addresses.add(item[4][0])
    except OSError:
        pass

    filtered = sorted(address for address in addresses if _is_advertisable_ipv4(address))
    host = advertise_host.strip()
    if host and _is_advertisable_ipv4(host):
        filtered = [host]
    return NetworkMetadata(lan_ips=tuple(filtered))


def merge_runtime_node_metadata(
    metadata: dict[str, object] | None,
    network: NetworkMetadata | None,
) -> dict[str, object]:
    result = dict(metadata or {})
    if network is not None:
        result["network"] = network.to_metadata()
    return result


def _is_advertisable_ipv4(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return address.version == 4 and not address.is_loopback and not address.is_link_local
