from dataclasses import dataclass

from pinecone.util.guid._integer import require_i64, signed_i64


@dataclass(frozen=True, slots=True)
class BitsAllocator:
    timestamp_bits: int
    worker_id_bits: int
    sequence_bits: int

    def __post_init__(self) -> None:
        widths = (self.timestamp_bits, self.worker_id_bits, self.sequence_bits)
        if any(type(width) is not int or width < 0 for width in widths):
            raise ValueError("Bit widths must be nonnegative integers")
        if 1 + sum(widths) != 64:
            raise ValueError(f"Bit layout must allocate 64 bits including sign, got {1 + sum(widths)}")

    @property
    def max_delta_seconds(self) -> int:
        return (1 << self.timestamp_bits) - 1

    @property
    def max_worker_id(self) -> int:
        return (1 << self.worker_id_bits) - 1

    @property
    def max_sequence(self) -> int:
        return (1 << self.sequence_bits) - 1

    @property
    def timestamp_shift(self) -> int:
        return self.worker_id_bits + self.sequence_bits

    def allocate(self, delta_seconds: int, worker_id: int, sequence: int) -> int:
        for value in (delta_seconds, worker_id, sequence):
            require_i64(value)
        return signed_i64(
            (delta_seconds << self.timestamp_shift) | (worker_id << self.sequence_bits) | sequence,
        )
