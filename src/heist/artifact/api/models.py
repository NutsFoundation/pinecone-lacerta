import asyncio
from dataclasses import dataclass, field
from enum import Enum
import hashlib
import logging
import math
from pathlib import Path
import re
from typing import Any
from heist.scheme import SchemeSnapshot


class ExecutionMode(str, Enum):
    InProcess = "InProcess"
    Subprocess = "Subprocess"


class ExecutionState(str, Enum):
    Pending = "Pending"
    Running = "Running"
    Stopping = "Stopping"
    Finished = "Finished"


class TerminationReason(str, Enum):
    Completed = "Completed"
    Failed = "Failed"
    InitFailure = "InitFailure"
    Cancelled = "Cancelled"
    TimedOut = "TimedOut"
    Killed = "Killed"


@dataclass(frozen=True)
class ArtifactRef:
    source: str
    sha256: str

    def __post_init__(self) -> None:
        if not self.source or not re.fullmatch(r"[0-9a-f]{64}", self.sha256):
            raise ValueError("Artifact source and lowercase SHA-256 are required")

    @classmethod
    def from_file(cls, path: str | Path) -> "ArtifactRef":
        source = Path(path).resolve(strict=True)
        digest = hashlib.sha256()
        with source.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return cls(str(source), digest.hexdigest())


@dataclass(frozen=True)
class PreparedArtifact:
    sha256: str
    site: Path
    name: str
    version: str
    entry_points: tuple[tuple[str, str], ...]
    top_levels: tuple[str, ...]

    def entry(self, name: str) -> str:
        for key, value in self.entry_points:
            if key == name:
                return value
        raise ValueError(f"Artifact entry not found: {name}")


@dataclass(frozen=True)
class RuntimeConfig:
    cache_root: Path
    work_root: Path
    max_concurrency: int = 4
    max_records: int = 1024
    startup_timeout_seconds: float = 20
    stop_grace_seconds: float = 5
    log_limit_bytes: int = 8 * 1024 * 1024
    download_timeout_seconds: float = 30
    max_wheel_bytes: int = 64 * 1024 * 1024
    max_expanded_bytes: int = 256 * 1024 * 1024

    def __post_init__(self) -> None:
        object.__setattr__(self, "cache_root", Path(self.cache_root).resolve())
        object.__setattr__(self, "work_root", Path(self.work_root).resolve())
        for value in (self.max_concurrency, self.max_records, self.log_limit_bytes,
                      self.max_wheel_bytes, self.max_expanded_bytes):
            if type(value) is not int or value <= 0:
                raise ValueError("Artifact limits must be positive integers")
        for value in (self.startup_timeout_seconds, self.stop_grace_seconds, self.download_timeout_seconds):
            positive_seconds(value)


@dataclass(frozen=True)
class ArtifactContext:
    execution_guid: str
    arguments: dict[str, Any]
    logger: logging.Logger
    stop_requested: asyncio.Event = field(default_factory=asyncio.Event)
    services: object | None = None
    log_context: dict[str, str] = field(default_factory=dict)
    scheme: SchemeSnapshot | None = None


@dataclass(frozen=True)
class ArtifactResult:
    execution_guid: str
    reason: TerminationReason
    exit_code: int
    start_time_millis: int
    finish_time_millis: int
    error: str = ""
    os_pid: int | None = None


def positive_seconds(value: float) -> None:
    if isinstance(value, bool) or not math.isfinite(value) or value <= 0:
        raise ValueError("Timeout must be finite and positive")
