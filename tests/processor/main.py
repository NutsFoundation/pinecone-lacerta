from pathlib import Path

from heist.manhattan.processor import ManhattanProcessor
from odin.proc.entrypoint import run_processor


def main() -> int:
    return run_processor(ManhattanProcessor, default_config=Path(__file__).with_name("config.json5"))


if __name__ == "__main__":
    raise SystemExit(main())
