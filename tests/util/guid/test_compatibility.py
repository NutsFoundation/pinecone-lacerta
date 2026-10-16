from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from pinecone.util.guid import BitsAllocator, DefaultGuid64Allocator, GUID64, UUIDGUID, WorkerIdAssigner


@pytest.fixture(scope="module")
def vectors() -> dict:
    return json.loads(Path(__file__).with_name("go_vectors.json").read_text(encoding="utf-8"))


def test_uuid_vectors(vectors: dict) -> None:
    for row in vectors["uuid"]:
        guid = UUIDGUID.parse(row["text"])
        assert str(guid) == row["text"]
        assert bytes(guid) == guid.bytes_be() == bytes.fromhex(row["be"])
        assert guid.bytes_le().hex() == row["le"]
        assert guid.hash_code64() == row["hash"]
        assert int(guid) == guid.int64() == row["int64"]
        assert guid.high64() == row["high"]
        assert guid.low64() == row["low"]
        assert (guid.sizeof(), guid.bitsof()) == (16, 128)


def test_guid64_vectors(vectors: dict) -> None:
    for row in vectors["i64"]:
        guid = GUID64(row["int64"])
        assert str(guid) == row["text"]
        assert GUID64.parse(str(guid)) == guid
        assert bytes(guid) == guid.bytes_le() == bytes.fromhex(row["le"])
        assert guid.bytes_be().hex() == row["be"]
        assert guid.hash_code64() == row["hash"]
        assert int(guid) == guid.int64() == row["int64"]
        assert guid.delta_seconds() == row["delta"]
        assert guid.worker_id() == row["worker"]
        assert guid.sequence() == row["sequence"]
        assert (guid.sizeof(), guid.bitsof()) == (8, 64)


def test_guid64_go_scanner_behavior(vectors: dict) -> None:
    for row in vectors["parse64"]:
        if row["valid"]:
            assert int(GUID64.parse(row["input"])) == row["int64"]
        else:
            with pytest.raises(ValueError, match="Invalid GUID64"):
                GUID64.parse(row["input"])


def test_allocation_vectors_and_local_explanation(vectors: dict) -> None:
    for row in vectors["allocations"]:
        time_bits, worker_bits, seq_bits = row["layout"]
        bits = BitsAllocator(time_bits, worker_bits, seq_bits)
        assert bits.allocate(row["delta"], row["worker"], row["sequence"]) == row["int64"]
        worker = Mock(spec=WorkerIdAssigner)
        worker.assign_worker_id.return_value = row["worker"]
        allocator = DefaultGuid64Allocator(worker, time_bits=time_bits, worker_bits=worker_bits, seq_bits=seq_bits)
        expected = dict(row["explainUTC"])
        instant = datetime.strptime(expected["timestamp"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        expected["timestamp"] = instant.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        assert json.loads(allocator.explain(row["int64"])) == expected


def test_allocator_and_value_layouts_remain_distinct() -> None:
    raw = BitsAllocator(28, 22, 13).allocate(1, 1 << 21, 0)
    guid = GUID64(raw)
    assert int(guid) == 51539607552
    assert guid.delta_seconds() == 3
    assert guid.worker_id() == 0
    assert GUID64.parse(str(guid)) == guid


@pytest.mark.parametrize("wrapper", ["{}", "{{{}}}", "URN:UUID:{}", "[{}]", "x{}y", " \t{}\n"])
def test_uuid_go_parse_forms(wrapper: str) -> None:
    raw = "00112233-4455-6677-8899-AABBCCDDEEFF"
    assert str(UUIDGUID.parse(wrapper.format(raw))) == raw.lower()
    assert UUIDGUID.parse(raw.replace("-", "")) == UUIDGUID.parse(raw)


@pytest.mark.parametrize("raw", ["", "not-a-guid", "00112233_4455-6677-8899-aabbccddeeff", "0" * 31, "g" * 32, "urn:wrong:" + "0" * 36])
def test_uuid_invalid_input(raw: str) -> None:
    with pytest.raises(ValueError):
        UUIDGUID.parse(raw)


def test_value_objects_are_immutable_and_compare() -> None:
    low = UUIDGUID.parse("00000000-0000-0000-0000-000000000000")
    high = UUIDGUID.parse("ffffffff-ffff-ffff-ffff-ffffffffffff")
    assert low.compare(high) == -1
    assert high.compare(low) == 1
    assert low.compare(low) == 0
    assert low.compare(None) == 1
    assert GUID64(-1).compare(GUID64(0)) == -1
    assert GUID64(1).compare(GUID64(0)) == 1
    assert GUID64(0).compare(GUID64(0)) == 0
    assert GUID64(0).compare(None) == 1
    assert GUID64(0).compare(high) == -1
    assert high.compare(GUID64(0)) == 1
    for guid in (low, GUID64(0)):
        with pytest.raises(FrozenInstanceError):
            guid.value = 1


@pytest.mark.parametrize("value", [-(1 << 63) - 1, 1 << 63])
def test_guid64_rejects_out_of_range_python_integer(value: int) -> None:
    with pytest.raises(OverflowError):
        GUID64(value)


def test_value_object_type_validation() -> None:
    with pytest.raises(TypeError):
        UUIDGUID("00112233-4455-6677-8899-aabbccddeeff")
    with pytest.raises(TypeError):
        GUID64(True)
