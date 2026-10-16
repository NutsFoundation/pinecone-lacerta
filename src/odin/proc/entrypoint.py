import argparse
from collections.abc import Sequence
import logging
from pathlib import Path

import grpc

from odin.proc.processor import Processor


def run_processor(
    processor_type: type[Processor], argv: Sequence[str] | None = None, *,
    default_config: Path | None = None,
) -> int:
    parser = argparse.ArgumentParser(description="Python Odin processor registration host (execution unavailable)")
    parser.add_argument("--config", type=Path, default=default_config, required=default_config is None)
    parser.add_argument("--startup-timeout", type=float, default=30)
    parser.add_argument("--duration", type=float, help="Stop after this many registered seconds (smoke test)")
    args = parser.parse_args(argv)
    try:
        processor = processor_type.from_config_file(args.config)
        processor.run_forever(startup_timeout=args.startup_timeout, duration=args.duration)
    except (OSError, ValueError, RuntimeError, grpc.RpcError):
        logging.getLogger(__name__).exception("Processor startup or runtime failed")
        return 1
    return 0
