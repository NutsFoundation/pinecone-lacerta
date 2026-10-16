from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

import pytest

from heist.artifact import ArtifactRef, ArtifactRuntime, RuntimeConfig


@pytest.fixture
def artifact_root():
    with TemporaryDirectory(prefix="pa-") as directory:
        yield Path(directory)


@pytest.fixture
def wheel_factory(artifact_root):
    def build(code: str, *, name: str | None = None, version="0.1.0", requires_python=">=3.10", dependencies=()):
        name = name or "pa_" + uuid4().hex[:12]
        root = artifact_root / (name + "-" + version)
        package = root / "src" / name
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "entry.py").write_text(code, encoding="utf-8")
        (package / "resource.txt").write_text("wheel resource", encoding="utf-8")
        (root / "pyproject.toml").write_text(
            '[build-system]\nrequires = ["setuptools>=68"]\nbuild-backend = "setuptools.build_meta"\n'
            f'[project]\nname = "{name}"\nversion = "{version}"\nrequires-python = "{requires_python}"\n'
            f'dependencies = {list(dependencies)!r}\n'
            f'[project.entry-points."pinecone.artifacts"]\nmain = "{name}.entry:main"\n'
            '[tool.setuptools.packages.find]\nwhere = ["src"]\n'
            '[tool.setuptools.package-data]\n"*" = ["*.txt"]\n', encoding="utf-8",
        )
        result = subprocess.run(
            [sys.executable, "-m", "build", "--wheel", "--no-isolation"], cwd=root,
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        return ArtifactRef.from_file(next((root / "dist").glob("*.whl")))
    return build


@pytest.fixture
def runtime(artifact_root):
    return ArtifactRuntime(RuntimeConfig(
        artifact_root / "cache", artifact_root / "work", stop_grace_seconds=0.2, startup_timeout_seconds=5,
        log_limit_bytes=1024,
    ))
