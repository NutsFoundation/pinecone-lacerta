from configparser import ConfigParser
import base64
from email.parser import BytesParser
import hashlib
from importlib.metadata import Distribution, PackageNotFoundError, version
from pathlib import Path, PurePosixPath
import re
import stat
import sys
from zipfile import ZipFile

from installer.sources import WheelFile
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.tags import sys_tags
from packaging.utils import canonicalize_name, parse_wheel_filename

from heist.artifact.api.models import PreparedArtifact, RuntimeConfig


ENTRY_GROUP = "pinecone.artifacts"
RESERVED = {"pinecone", "heist", "odin", "grpc", "installer", "packaging", "filelock"}


def inspect_wheel(path: Path, digest: str, site: Path, config: RuntimeConfig) -> PreparedArtifact:
    name, wheel_version, _, tags = parse_wheel_filename(path.name)
    if not tags.intersection(sys_tags()) or any(t.abi != "none" or t.platform != "any" for t in tags):
        raise ValueError("Only compatible pure Python wheels are supported")
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > 10000 or sum(e.file_size for e in entries) > config.max_expanded_bytes:
            raise ValueError("Wheel expanded size/file count exceeds limit")
        seen = set()
        top_levels = set()
        metadata_dirs = set()
        for item in entries:
            raw = item.filename.rstrip("/")
            parts = PurePosixPath(raw).parts
            if not parts or raw.startswith("/") or "\\" in raw or ":" in raw or any(
                p in (".", "..") or p.endswith((".", " ")) for p in raw.split("/")
            ):
                raise ValueError(f"Unsafe wheel member: {raw}")
            folded = raw.casefold()
            if folded in seen or stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError(f"Duplicate or symbolic wheel member: {raw}")
            seen.add(folded)
            if parts[0].endswith(".dist-info"):
                metadata_dirs.add(parts[0])
                continue
            if parts[0].endswith(".data") or folded.endswith((".pth", ".pyd", ".so", ".dll", ".pyc")):
                raise ValueError("Thin wheels must contain packages/resources, not data schemes or native/startup hooks")
            top = parts[0].removesuffix(".py")
            if not top.isidentifier() or top.casefold() in RESERVED or top.casefold() in sys.stdlib_module_names:
                raise ValueError(f"Reserved or invalid artifact module: {top}")
            top_levels.add(top)
        if len(metadata_dirs) != 1 or not top_levels:
            raise ValueError("Wheel must contain one distribution and at least one Python module")
        metadata_dir = next(iter(metadata_dirs))
        metadata = BytesParser().parsebytes(archive.read(f"{metadata_dir}/METADATA"))
        wheel = BytesParser().parsebytes(archive.read(f"{metadata_dir}/WHEEL"))
        if wheel.get("Root-Is-Purelib", "").lower() != "true":
            raise ValueError("Wheel must use purelib")
        if canonicalize_name(metadata["Name"]) != name or str(wheel_version) != metadata["Version"]:
            raise ValueError("Wheel filename and package metadata disagree")
        if not SpecifierSet(metadata.get("Requires-Python", "")).contains(
            ".".join(map(str, sys.version_info[:3])), prereleases=True,
        ):
            raise ValueError("Artifact Requires-Python is incompatible with this interpreter")
        for text in metadata.get_all("Requires-Dist", []):
            requirement = Requirement(text)
            if requirement.marker and not requirement.marker.evaluate({"extra": ""}):
                continue
            if requirement.url or requirement.extras:
                raise ValueError(f"Artifact requires unsupported dependency URL/extras: {requirement}")
            try:
                installed = version(requirement.name)
            except PackageNotFoundError as exc:
                raise ValueError(f"Artifact dependency is not installed: {requirement.name}") from exc
            if not requirement.specifier.contains(installed, prereleases=True):
                raise ValueError(f"Artifact dependency mismatch: {requirement}, installed {installed}")
        parser = ConfigParser(interpolation=None)
        parser.optionxform = str
        parser.read_string(archive.read(f"{metadata_dir}/entry_points.txt").decode("utf-8"))
        if not parser.has_section(ENTRY_GROUP):
            raise ValueError(f"Wheel must declare [{ENTRY_GROUP}] entry points")
        exports = tuple(parser.items(ENTRY_GROUP))
        for key, value in exports:
            if not key or not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*", value):
                raise ValueError(f"Invalid artifact entry: {key}={value}")
            if value.split(".")[0].split(":")[0] not in top_levels:
                raise ValueError("Entry point must belong to the artifact")
        if not exports:
            raise ValueError("Artifact has no entry points")
    with WheelFile.open(path) as source:
        source.validate_record(validate_contents=True)
    return PreparedArtifact(digest, site, str(name), str(wheel_version), exports, tuple(sorted(top_levels)))


def verify_installation(artifact: PreparedArtifact) -> None:
    metadata_dirs = list(artifact.site.glob("*.dist-info"))
    if len(metadata_dirs) != 1:
        raise ValueError("Artifact installation metadata is missing or ambiguous")
    distribution = Distribution.at(metadata_dirs[0])
    records = distribution.files
    if not records:
        raise ValueError("Artifact installation RECORD is missing")
    for record in records:
        path = Path(distribution.locate_file(record)).resolve()
        if not path.is_relative_to(artifact.site.resolve()) or not path.is_file():
            raise ValueError("Artifact installation contains a missing or unsafe path")
        if record.hash is not None:
            digest = hashlib.new(record.hash.mode)
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            actual = base64.urlsafe_b64encode(digest.digest()).rstrip(b"=").decode("ascii")
            if actual != record.hash.value or path.stat().st_size != record.size:
                raise ValueError(f"Artifact installation integrity mismatch: {record}")
