from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import UUID, RFC_4122

import pytest

from pinecone.util.guid import UUIDGUID, UUIDV7GuidAllocator


def test_uuid7_on_python_310_and_parse() -> None:
    allocator = UUIDV7GuidAllocator()
    values = [allocator.next_guid() for _ in range(100)]
    assert len(set(values)) == 100
    assert all(guid.value.version == 7 and guid.value.variant == RFC_4122 for guid in values)
    assert [str(guid) for guid in values] == sorted(str(guid) for guid in values)
    assert allocator.parse(str(values[0])) == values[0]


def test_threaded_generation_across_allocators() -> None:
    allocators = [UUIDV7GuidAllocator() for _ in range(8)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        values = list(pool.map(lambda index: allocators[index % 8].next_guid(), range(2000)))
    assert len(set(values)) == 2000
    assert all(value.value.version == 7 for value in values)


def test_entropy_failure_falls_back_to_uuid4_and_logs(caplog) -> None:
    value = UUID("00112233-4455-4677-8899-aabbccddeeff")
    with patch("pinecone.util.guid.i128.allocator.uuid6.uuid7", side_effect=OSError("entropy unavailable")), patch(
        "pinecone.util.guid.i128.allocator.uuid.uuid4", return_value=value,
    ):
        assert UUIDV7GuidAllocator().next_guid() == UUIDGUID(value)
    assert "UUIDv4 fallback" in caplog.text


def test_entropy_failure_in_both_generators_propagates() -> None:
    first = OSError("uuid7 unavailable")
    last = OSError("uuid4 unavailable")
    with patch("pinecone.util.guid.i128.allocator.uuid6.uuid7", side_effect=first), patch(
        "pinecone.util.guid.i128.allocator.uuid.uuid4", side_effect=last,
    ):
        with pytest.raises(OSError, match="uuid4 unavailable") as error:
            UUIDV7GuidAllocator().next_guid()
    assert error.value.__context__ is first


def test_programming_error_is_not_hidden_by_fallback() -> None:
    with patch("pinecone.util.guid.i128.allocator.uuid6.uuid7", side_effect=ValueError("invalid generator")), patch(
        "pinecone.util.guid.i128.allocator.uuid.uuid4",
    ) as fallback:
        with pytest.raises(ValueError, match="invalid generator"):
            UUIDV7GuidAllocator().next_guid()
        fallback.assert_not_called()
