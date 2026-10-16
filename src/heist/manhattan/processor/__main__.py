from heist.manhattan.processor import ManhattanProcessor
from odin.proc.entrypoint import run_processor


def main() -> int:
    return run_processor(ManhattanProcessor)


if __name__ == "__main__":
    raise SystemExit(main())
