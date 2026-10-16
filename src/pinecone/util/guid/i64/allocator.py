from collections.abc import Callable
from datetime import datetime, timezone
import json
import logging
from threading import Lock
import time

from pinecone.util.guid._integer import MASK64, require_i64
from pinecone.util.guid.allocator import WorkerIdAssigner
from pinecone.util.guid.i64.bits import BitsAllocator
from pinecone.util.guid.i64.guid import GUID64
from pinecone.util.guid.i64.worker import RandomWorkerIdAssigner


_LOGGER = logging.getLogger(__name__)


def _unix_seconds() -> int:
    return time.time_ns() // 1_000_000_000


class DefaultGuid64Allocator:
    DEFAULT_EPOCH = "2026-07-01"

    def __init__(
        self, worker_id_assigner: WorkerIdAssigner | None = None, *,
        time_bits: int = 28, worker_bits: int = 22, seq_bits: int = 13,
        epoch: str = DEFAULT_EPOCH, clock: Callable[[], int] = _unix_seconds,
    ) -> None:
        for width in (time_bits, worker_bits, seq_bits):
            if type(width) is not int:
                raise TypeError("Bit widths must be integers")
        self._bits = BitsAllocator(
            time_bits if time_bits > 0 else 28,
            worker_bits if worker_bits > 0 else 22,
            seq_bits if seq_bits > 0 else 13,
        )
        epoch_time = datetime.strptime(self.DEFAULT_EPOCH, "%Y-%m-%d")
        if epoch:
            try:
                parsed = datetime.strptime(epoch, "%Y-%m-%d")
                if parsed.strftime("%Y-%m-%d") != epoch:
                    raise ValueError("Epoch must use yyyy-MM-dd")
                epoch_time = parsed
            except ValueError:
                _LOGGER.warning("Invalid GUID64 epoch %r; using Go default %s", epoch, self.DEFAULT_EPOCH)
        self._epoch_seconds = int(epoch_time.replace(tzinfo=timezone.utc).timestamp())
        assigner = worker_id_assigner if worker_id_assigner is not None else RandomWorkerIdAssigner()
        self._worker_id = assigner.assign_worker_id()
        require_i64(self._worker_id)
        if self._worker_id > self._bits.max_worker_id:
            raise ValueError(f"Worker ID {self._worker_id} exceeds maximum {self._bits.max_worker_id}")
        self._clock = clock
        self._lock = Lock()
        self._last_second = -1
        self._sequence = 0

    @property
    def bits(self) -> BitsAllocator:
        return self._bits

    @property
    def epoch_seconds(self) -> int:
        return self._epoch_seconds

    @property
    def worker_id(self) -> int:
        return self._worker_id

    def next_guid64(self) -> GUID64:
        return GUID64(self.next_guid_i64())

    def next_guid_i64(self) -> int:
        with self._lock:
            current = self._current_second()
            if current < self._last_second:
                raise RuntimeError(f"Clock moved backwards, refusing for {self._last_second - current} seconds")
            sequence = 0
            if current == self._last_second:
                sequence = (self._sequence + 1) & self._bits.max_sequence
                if sequence == 0:
                    current = self._current_second()
                    while current <= self._last_second:
                        time.sleep(0.001)
                        current = self._current_second()
            # Commit state only after a successful wait (errors must not reuse a sequence).
            self._last_second = current
            self._sequence = sequence
            return self._bits.allocate(current - self._epoch_seconds, self._worker_id, sequence)

    def _current_second(self) -> int:
        current = self._clock()
        require_i64(current)
        if current - self._epoch_seconds > self._bits.max_delta_seconds:
            raise OverflowError(f"Timestamp bits exhausted, refusing GUID generation, now: {current}")
        return current

    def explain(self, guid64: int) -> str:
        require_i64(guid64)
        unsigned = guid64 & MASK64
        delta = unsigned >> self._bits.timestamp_shift
        timestamp = datetime.fromtimestamp(self._epoch_seconds + delta).strftime("%Y-%m-%d %H:%M:%S")
        return json.dumps({
            "UID": str(guid64),
            "timestamp": timestamp,
            "workerId": str((unsigned >> self._bits.sequence_bits) & self._bits.max_worker_id),
            "sequence": str(unsigned & self._bits.max_sequence),
        }, separators=(",", ":"))
