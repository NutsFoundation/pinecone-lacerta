"""Generate RedQueen bindings from the authoritative RedQueen proto checkout."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proto_root", type=Path)
    args = parser.parse_args()
    source = args.proto_root.resolve(strict=True)
    destination = Path(__file__).resolve().parents[1] / "src"
    namespace = "pinecone/hydra/lodestone/service/redqueen/protocol"
    files = ("service_control.proto", "service_meta.proto")
    for name in files:
        if not (source / name).is_file():
            parser.error(f"Missing authoritative protocol: {source / name}")
    with TemporaryDirectory(prefix="redqueen-proto-") as temporary:
        staged = Path(temporary) / namespace
        staged.mkdir(parents=True)
        for name in files:
            shutil.copyfile(source / name, staged / name)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "grpc_tools.protoc",
                f"-I{temporary}",
                f"--python_out={destination}",
                f"--pyi_out={destination}",
                f"--grpc_python_out={destination}",
                *(f"{namespace}/{name}" for name in files),
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
