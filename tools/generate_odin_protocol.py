"""Generate bindings directly from an Odin checkout, without copying its protos."""

import argparse
from pathlib import Path
import subprocess
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proto_root", type=Path)
    args = parser.parse_args()
    source = args.proto_root.resolve(strict=True)
    destination = Path(__file__).resolve().parents[1] / "src"
    namespace = "odin/protocol/generated"
    files = ("processor_lifecycle.proto", "remote_process_lifecycle.proto")
    for name in files:
        if not (source / name).is_file():
            parser.error(f"Missing authoritative protocol: {source / name}")
    subprocess.run(
        [
            sys.executable, "-m", "grpc_tools.protoc",
            f"-I{namespace}={source}",
            f"--python_out={destination}",
            f"--pyi_out={destination}",
            f"--grpc_python_out={destination}",
            *(f"{namespace}/{name}" for name in files),
        ],
        check=True,
    )


if __name__ == "__main__":
    main()
