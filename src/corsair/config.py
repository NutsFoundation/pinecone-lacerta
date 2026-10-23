from dataclasses import dataclass, field
import math
from urllib.parse import urlsplit


@dataclass(frozen=True)
class CorsairConfig:
    endpoint_root: str
    token: str = field(repr=False)
    connect_timeout_seconds: float = 3
    read_timeout_seconds: float = 35
    max_connections: int = 4
    max_request_bytes: int = 4 * 1024 * 1024
    max_response_bytes: int = 8 * 1024 * 1024
    max_batch_size: int = 500

    def __post_init__(self) -> None:
        endpoint = self.endpoint_root.strip().rstrip("/")
        parsed = urlsplit(endpoint)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment):
            raise ValueError("Corsair endpoint must be an HTTP(S) root without credentials/query/fragment")
        if not self.token.strip() or "\r" in self.token or "\n" in self.token:
            raise ValueError("Corsair token is required and must be a single line")
        object.__setattr__(self, "endpoint_root", endpoint)
        for value in (self.connect_timeout_seconds, self.read_timeout_seconds):
            if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
                raise ValueError("Corsair timeouts must be finite and positive")
        for value in (self.max_connections, self.max_request_bytes,
                      self.max_response_bytes, self.max_batch_size):
            if type(value) is not int or value <= 0:
                raise ValueError("Corsair limits must be positive integers")
