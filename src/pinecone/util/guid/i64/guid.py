from dataclasses import dataclass
import re
from typing import ClassVar

from pinecone.util.guid._integer import MASK64, require_i64, signed_i64
from pinecone.util.guid.allocator import GUID


@dataclass(frozen=True, slots=True)
class GUID64:
    """Go GUID64 value layout, intentionally separate from allocator defaults."""

    value: int
    TIMESTAMP_BITS: ClassVar[int] = 29
    WORKER_ID_BITS: ClassVar[int] = 21
    SEQUENCE_BITS: ClassVar[int] = 13

    def __post_init__(self) -> None:
        require_i64(self.value)

    @classmethod
    def parse(cls, raw: str) -> "GUID64":
        # fmt.Sscanf("%x-%x-%x") accepts signed fields and ignores trailing text.
        match = re.match(r"[^\S\n]*([+-]?[0-9a-fA-F]+)-[^\S\n]*([+-]?[0-9a-fA-F]+)-[^\S\n]*([+-]?[0-9a-fA-F]+)", raw)
        if match is None:
            raise ValueError(f"Invalid GUID64 format: {raw!r}")
        fields = tuple(int(field, 16) for field in match.groups())
        try:
            for field in fields:
                require_i64(field)
        except OverflowError as exc:
            raise ValueError(f"Invalid GUID64 format: {raw!r}") from exc
        delta, worker, sequence = fields
        return cls(signed_i64((delta << 34) | (worker << 13) | sequence))

    def __str__(self) -> str:
        return f"{self.delta_seconds():07x}-{self.worker_id():06x}-{self.sequence():04x}"

    def __int__(self) -> int:
        return self.value

    def int64(self) -> int:
        return self.value

    def __bytes__(self) -> bytes:
        return self.bytes_le()

    def bytes_le(self) -> bytes:
        return self.hash_code64().to_bytes(8, "little")

    def bytes_be(self) -> bytes:
        return self.hash_code64().to_bytes(8, "big")

    def hash_code64(self) -> int:
        return self.value & MASK64

    def delta_seconds(self) -> int:
        return self.hash_code64() >> (self.WORKER_ID_BITS + self.SEQUENCE_BITS)

    def worker_id(self) -> int:
        return (self.hash_code64() >> self.SEQUENCE_BITS) & ((1 << self.WORKER_ID_BITS) - 1)

    def sequence(self) -> int:
        return self.hash_code64() & ((1 << self.SEQUENCE_BITS) - 1)

    def compare(self, other: GUID | None) -> int:
        if other is None:
            return 1
        if isinstance(other, GUID64):
            return (self.value > other.value) - (self.value < other.value)
        return (str(self) > str(other)) - (str(self) < str(other))

    def sizeof(self) -> int:
        return 8

    def bitsof(self) -> int:
        return 64
