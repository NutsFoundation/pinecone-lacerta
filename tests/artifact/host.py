import argparse
import asyncio
import logging
from pathlib import Path
import signal
import sys


PROJECT_ROOT = Path(__file__).parents[2]
SOURCE_ROOT = PROJECT_ROOT / "src"
if SOURCE_ROOT.is_dir():
    sys.path.insert(0, str(SOURCE_ROOT))

from heist.artifact import ArtifactRuntime, RuntimeConfig
from heist.manhattan.processor import ManhattanProcessor
from heist.manhattan.processor.artifact_image import PythonArtifactImage


DEFAULT_CONFIG = Path(__file__).parents[1] / "processor" / "config.json5"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Python Artifact Odin host for the artifact smoke system.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--cache-root", type=Path, default=Path("build/artifact-cache"))
    parser.add_argument("--work-root", type=Path, default=Path("build/artifact-work"))
    parser.add_argument("--startup-timeout", type=float, default=30)
    return parser.parse_args()


async def serve(args: argparse.Namespace) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    shutdown = asyncio.Event()
    loop = asyncio.get_running_loop()
    for item in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(item, shutdown.set)
        except (NotImplementedError, RuntimeError):
            pass
    if hasattr(signal, "SIGBREAK"):
        try:
            loop.add_signal_handler(signal.SIGBREAK, shutdown.set)
        except (NotImplementedError, RuntimeError):
            pass

    async with ArtifactRuntime(RuntimeConfig(args.cache_root, args.work_root)) as runtime:
        processor = ManhattanProcessor.from_config_file(
            args.config,
            images=(PythonArtifactImage(runtime),),
        )
        await processor.serve(shutdown=shutdown, startup_timeout=args.startup_timeout)


def main() -> int:
    args = parse_args()
    try:
        asyncio.run(serve(args))
    except (OSError, RuntimeError, ValueError):
        logging.getLogger(__name__).exception("Python artifact host failed")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
