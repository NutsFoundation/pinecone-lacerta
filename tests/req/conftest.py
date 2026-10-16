import os
import sys
from pathlib import Path


sdk_root = Path(os.environ.get(
    "ETHER_DREQ_SDK_PYTHON",
    r"\\b-serverwolf\PaladinHive\MyFiles\CodeScript\Project\Hazelnut\Sauron\ethercyber-prime\d-req-sdk\python",
))
if (sdk_root / "dreq").is_dir():
    sys.path.insert(0, str(sdk_root))
