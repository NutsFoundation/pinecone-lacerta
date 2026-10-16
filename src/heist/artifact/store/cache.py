import asyncio
from contextlib import closing
import hashlib
from pathlib import Path
import sys
import time
from tempfile import TemporaryDirectory
from typing import BinaryIO
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen

from filelock import FileLock
from installer import install
from installer.destinations import SchemeDictionaryDestination
from installer.sources import WheelFile

from heist.artifact.api.models import ArtifactRef, PreparedArtifact, RuntimeConfig
from heist.artifact.store.source import ArtifactObjectReader
from heist.artifact.store.wheel import inspect_wheel, verify_installation


class ArtifactStore:
    def __init__(self, config: RuntimeConfig, *, readers: tuple[ArtifactObjectReader, ...] = ()) -> None:
        self.config = config
        self.readers = tuple(readers)
        self._downloads = asyncio.Semaphore(config.max_concurrency)

    async def prepare(self, reference: ArtifactRef) -> PreparedArtifact:
        async with self._downloads:
            operation = asyncio.create_task(asyncio.to_thread(self._prepare, reference))
            try:
                return await asyncio.shield(operation)
            except asyncio.CancelledError:
                # Do not release the preparation slot while its filesystem operation is running.
                await operation
                raise

    def _prepare(self, reference: ArtifactRef) -> PreparedArtifact:
        root = self.config.cache_root
        root.mkdir(parents=True, exist_ok=True)
        target = root / reference.sha256
        with FileLock(str(root / f"{reference.sha256}.lock"), timeout=self.config.download_timeout_seconds):
            if target.exists():
                wheels = list(target.glob("*.whl"))
                if len(wheels) != 1 or not (target / "site").is_dir():
                    raise ValueError("Incomplete artifact cache; remove it explicitly while no execution uses it")
                self._check_hash(wheels[0], reference.sha256)
                prepared = inspect_wheel(wheels[0], reference.sha256, target / "site", self.config)
                verify_installation(prepared)
                return prepared
            with TemporaryDirectory(prefix="prepare-", dir=root) as temporary:
                stage = Path(temporary) / "artifact"
                stage.mkdir()
                source = self._fetch(reference.source, stage)
                self._check_hash(source, reference.sha256)
                inspect_wheel(source, reference.sha256, stage / "site", self.config)
                site = stage / "site"
                destination = SchemeDictionaryDestination(
                    {key: str(site) for key in ("purelib", "platlib", "headers", "scripts", "data")},
                    interpreter=sys.executable, script_kind="win-amd64" if sys.platform == "win32" else "posix",
                    bytecode_optimization_levels=(),
                )
                with WheelFile.open(source) as wheel:
                    install(wheel, destination, additional_metadata={})
                verify_installation(inspect_wheel(source, reference.sha256, site, self.config))
                stage.rename(target)
                return inspect_wheel(target / source.name, reference.sha256, target / "site", self.config)

    def _fetch(self, source: str, stage: Path) -> Path:
        remote = source.startswith(("http://", "https://"))
        parsed = urlsplit(source) if "://" in source else None
        name_source = unquote(parsed.path) if parsed is not None else source
        name = Path(name_source).name
        if not name.endswith(".whl") or "/" in name or "\\" in name:
            raise ValueError("Artifact source must name a .whl file")
        if parsed and (parsed.username or parsed.password):
            raise ValueError("Credentials must not be embedded in artifact URLs")
        target = stage / name
        reader = next((reader for reader in self.readers if reader.supports(source)), None)
        if reader is not None:
            stream = reader.read(source)
        elif remote:
            stream = urlopen(source, timeout=self.config.download_timeout_seconds)
        else:
            stream = Path(source).open("rb")
        with closing(stream), target.open("wb") as output:
            self._copy(stream, output)
        return target

    def _copy(self, stream: BinaryIO, output: BinaryIO) -> None:
        total = 0
        deadline = time.monotonic() + self.config.download_timeout_seconds
        while chunk := stream.read(1024 * 1024):
            if time.monotonic() > deadline:
                raise TimeoutError("Artifact download deadline exceeded")
            total += len(chunk)
            if total > self.config.max_wheel_bytes:
                raise ValueError("Wheel download exceeds size limit")
            output.write(chunk)

    @staticmethod
    def _check_hash(path: Path, expected: str) -> None:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise ValueError("Artifact SHA-256 mismatch")
