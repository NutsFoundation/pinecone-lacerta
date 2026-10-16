from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from unittest.mock import Mock, patch

import pytest

from pinecone.util.guid import BitsAllocator, DefaultGuid64Allocator, GUID64, RandomWorkerIdAssigner, WorkerIdAssigner


EPOCH = int(datetime(2026, 7, 1, tzinfo=timezone.utc).timestamp())


@pytest.fixture
def worker() -> Mock:
    assigner = Mock(spec=WorkerIdAssigner)
    assigner.assign_worker_id.return_value = 42
    return assigner


def test_default_layout_epoch_and_single_worker_assignment(worker: Mock) -> None:
    clock = Mock(side_effect=[EPOCH + 1, EPOCH + 1, EPOCH + 2])
    allocator = DefaultGuid64Allocator(worker, clock=clock)
    assert allocator.bits == BitsAllocator(28, 22, 13)
    assert allocator.epoch_seconds == EPOCH
    assert allocator.worker_id == 42
    assert allocator.next_guid_i64() == (1 << 35) | (42 << 13)
    assert allocator.next_guid64() == GUID64((1 << 35) | (42 << 13) | 1)
    assert allocator.next_guid_i64() == (2 << 35) | (42 << 13)
    worker.assign_worker_id.assert_called_once_with()


def test_concurrent_ids_are_unique_within_allocator(worker: Mock) -> None:
    allocator = DefaultGuid64Allocator(worker, clock=lambda: EPOCH + 1)
    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(lambda _: allocator.next_guid_i64(), range(4000)))
    assert len(set(ids)) == 4000
    assert sorted(value & 8191 for value in ids) == list(range(4000))
    worker.assign_worker_id.assert_called_once()


def test_sequence_exhaustion_waits_for_next_second(worker: Mock) -> None:
    clock = Mock(side_effect=[EPOCH + 1] * 7 + [EPOCH + 2, EPOCH + 2])
    allocator = DefaultGuid64Allocator(worker, time_bits=40, worker_bits=21, seq_bits=2, clock=clock)
    with patch("pinecone.util.guid.i64.allocator.time.sleep") as sleep:
        values = [allocator.next_guid_i64() for _ in range(6)]
    base = (1 << 23) | (42 << 2)
    assert values == [base, base + 1, base + 2, base + 3, base + (1 << 23), base + (1 << 23) + 1]
    assert sleep.call_count == 2


def test_clock_rollback_is_rejected_without_losing_state(worker: Mock) -> None:
    clock = Mock(side_effect=[EPOCH + 2, EPOCH + 1, EPOCH + 2])
    allocator = DefaultGuid64Allocator(worker, clock=clock)
    first = allocator.next_guid_i64()
    with pytest.raises(RuntimeError, match="Clock moved backwards.*1 seconds"):
        allocator.next_guid_i64()
    assert allocator.next_guid_i64() == first + 1


def test_timestamp_capacity_limit(worker: Mock) -> None:
    clock = Mock(side_effect=[EPOCH + (1 << 28) - 1, EPOCH + (1 << 28)])
    allocator = DefaultGuid64Allocator(worker, clock=clock)
    assert allocator.next_guid_i64() > 0
    with pytest.raises(OverflowError, match="Timestamp bits exhausted"):
        allocator.next_guid_i64()


def test_overflow_wait_failure_does_not_reissue_sequence(worker: Mock) -> None:
    clock = Mock(side_effect=[EPOCH + 1] * 5 + [OSError("clock unavailable"), EPOCH + 1, EPOCH + 2])
    allocator = DefaultGuid64Allocator(worker, time_bits=40, worker_bits=21, seq_bits=2, clock=clock)
    values = [allocator.next_guid_i64() for _ in range(4)]
    with pytest.raises(OSError, match="clock unavailable"):
        allocator.next_guid_i64()
    assert allocator.next_guid_i64() > values[-1]


def test_go_pre_epoch_and_negative_worker_behavior(worker: Mock) -> None:
    allocator = DefaultGuid64Allocator(worker, clock=lambda: EPOCH - 1)
    assert allocator.next_guid_i64() == -(1 << 35) | (42 << 13)
    worker.assign_worker_id.return_value = -1
    allocator = DefaultGuid64Allocator(worker, clock=lambda: EPOCH + 1)
    assert allocator.next_guid_i64() == -8192


def test_custom_epoch_and_nonpositive_options(worker: Mock) -> None:
    allocator = DefaultGuid64Allocator(worker, epoch="2026-01-01", time_bits=0, worker_bits=-1, seq_bits=0)
    assert allocator.epoch_seconds == int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())
    assert allocator.bits == BitsAllocator(28, 22, 13)


@pytest.mark.parametrize("epoch", ["", "invalid", "2026-7-01", "2026-02-30"])
def test_invalid_epoch_keeps_go_default(worker: Mock, epoch: str, caplog) -> None:
    allocator = DefaultGuid64Allocator(worker, epoch=epoch)
    assert allocator.epoch_seconds == EPOCH
    if epoch:
        assert "using Go default" in caplog.text


def test_worker_upper_boundary(worker: Mock) -> None:
    worker.assign_worker_id.return_value = (1 << 22) - 1
    assert DefaultGuid64Allocator(worker).worker_id == (1 << 22) - 1
    worker.assign_worker_id.return_value = 1 << 22
    with pytest.raises(ValueError, match="exceeds maximum"):
        DefaultGuid64Allocator(worker)


@pytest.mark.parametrize("widths", [(28, 21, 13), (-1, 51, 13), (28.0, 22, 13), (True, 49, 13)])
def test_invalid_layout(widths: tuple) -> None:
    with pytest.raises(ValueError):
        BitsAllocator(*widths)


def test_bit_allocation_wraps_like_go() -> None:
    assert BitsAllocator(28, 22, 13).allocate((1 << 29) - 1, (1 << 22) - 1, 8191) == -1


@pytest.mark.parametrize("signed,expected", [(42, 42), (-42, 42), (2345, 345), (-(1 << 63), -808)])
def test_random_worker_matches_go_signed_little_endian(signed: int, expected: int) -> None:
    with patch("pinecone.util.guid.i64.worker.os.urandom", return_value=signed.to_bytes(8, "little", signed=True)):
        assert RandomWorkerIdAssigner().assign_worker_id() == expected


def test_random_bound_and_entropy_failure(caplog) -> None:
    with patch("pinecone.util.guid.i64.worker.os.urandom", return_value=(42).to_bytes(8, "little")):
        assert RandomWorkerIdAssigner(0).assign_worker_id() == 42
        assert RandomWorkerIdAssigner(-1).assign_worker_id() == 42
        assert RandomWorkerIdAssigner(7).assign_worker_id() == 0
    with patch("pinecone.util.guid.i64.worker.os.urandom", side_effect=OSError("entropy unavailable")):
        assert RandomWorkerIdAssigner().assign_worker_id() == 0
    assert "worker ID 0" in caplog.text


def test_default_worker_and_local_timestamp_explanation() -> None:
    with patch("pinecone.util.guid.i64.worker.os.urandom", return_value=(42).to_bytes(8, "little")):
        allocator = DefaultGuid64Allocator(clock=lambda: EPOCH + 1)
    raw = allocator.next_guid_i64()
    assert json.loads(allocator.explain(raw)) == {
        "UID": str(raw), "timestamp": datetime.fromtimestamp(EPOCH + 1).strftime("%Y-%m-%d %H:%M:%S"),
        "workerId": "42", "sequence": "0",
    }
