from dataclasses import dataclass
import re
from uuid import UUID

from pinecone.util.guid._integer import MASK64, signed_i64
from pinecone.util.guid.allocator import GUID


@dataclass(frozen=True, slots=True)
class UUIDGUID:
    value: UUID

    def __post_init__(self) -> None:
        if not isinstance(self.value, UUID):
            raise TypeError("UUIDGUID requires a uuid.UUID value; use parse() for text")

    @classmethod
    def parse(cls, raw: str) -> "UUIDGUID":
        text = raw.strip()
        if len(text) == 45 and text[:9].lower() == "urn:uuid:":
            text = text[9:]
        elif len(text) == 38:
            # google/uuid.Parse examines only the middle 36 characters.
            text = text[1:-1]
        if not re.fullmatch(
            r"[0-9a-fA-F]{32}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",
            text,
        ):
            raise ValueError(f"Invalid UUID format: {raw!r}")
        return cls(UUID(text))

    def __str__(self) -> str:
        return str(self.value)

    def __bytes__(self) -> bytes:
        return self.bytes_be()

    def bytes_be(self) -> bytes:
        return self.value.bytes

    def bytes_le(self) -> bytes:
        # Pinecone reverses all 16 bytes, unlike uuid.UUID.bytes_le.
        return self.value.bytes[::-1]

    def compare(self, other: GUID | None) -> int:
        if other is None:
            return 1
        return (str(self) > str(other)) - (str(self) < str(other))

    def hash_code64(self) -> int:
        result = 14695981039346656037
        for byte in self.value.bytes:
            result = ((result ^ byte) * 1099511628211) & MASK64
        return result

    def int64(self) -> int:
        return signed_i64(self.hash_code64())

    def __int__(self) -> int:
        return self.int64()

    def high64(self) -> int:
        return self.value.int >> 64

    def low64(self) -> int:
        return self.value.int & MASK64

    def sizeof(self) -> int:
        return 16

    def bitsof(self) -> int:
        return 128
