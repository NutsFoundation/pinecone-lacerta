"""Launched by absolute SDK path under python -I; never inherits project source roots."""

from pathlib import Path
import sys


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from heist.artifact.worker.child import main
    main()
