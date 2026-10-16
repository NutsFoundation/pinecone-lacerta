import logging
import os

from pinecone.util.guid._integer import require_i64, signed_i64


_LOGGER = logging.getLogger(__name__)


class RandomWorkerIdAssigner:
    """Go-compatible random worker; not a distributed worker-ID registry."""

    def __init__(self, bound: int = 1000) -> None:
        require_i64(bound)
        self.bound = bound if bound > 0 else 1000

    def assign_worker_id(self) -> int:
        try:
            value = int.from_bytes(os.urandom(8), "little", signed=True)
        except OSError:
            _LOGGER.warning("Worker entropy failed; using Go-compatible worker ID 0", exc_info=True)
            return 0
        if value < 0:
            value = signed_i64(-value)
        # Go remainder truncates toward zero, including the MinInt64 negation edge.
        return value % self.bound if value >= 0 else -(abs(value) % self.bound)
