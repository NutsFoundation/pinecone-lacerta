import asyncio
from dataclasses import replace
import json
import unittest
from unittest.mock import Mock
from uuid import UUID, uuid4

import grpc

from heist.manhattan.processor import ManhattanProcessor
from odin.proc.config import GrpcControlConfig
from odin.proc.errors import ControlProtocolError, ProcessorRejectedError
from odin.protocol.generated import remote_process_lifecycle_pb2 as wire
from pinecone.util.guid import UUIDGUID, UUIDV7GuidAllocator
from .grpc_peer import OdinPeer, eventually


class ProcessorRegistrationTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.peer = OdinPeer()
        port = await self.peer.start()
        self.config = GrpcControlConfig(
            host="127.0.0.1", port=port, client_id=61001,
            client_guid="019e62b9-62c0-7e08-a9a7-f2df92900001", client_path="/tests/python",
            insecure=True, heartbeat_interval_seconds=0.02,
            reconnect_initial_seconds=0.02, reconnect_max_seconds=0.05,
        )
        self.processor = ManhattanProcessor("python-test", self.config)

    async def asyncTearDown(self) -> None:
        await self.processor.stop()
        await self.peer.stop()

    async def test_registers_only_after_ready_with_exact_metadata(self) -> None:
        self.peer.ready_delay = 0.05
        start = asyncio.create_task(self.processor.start(timeout=2))
        await eventually(lambda: bool(self.peer.musters))
        self.assertEqual([], self.peer.joins)
        registration = await start
        self.assertEqual("python-test", registration.name)
        self.assertEqual(self.config.client_id, registration.client_id)
        muster = self.peer.musters[0]
        self.assertEqual("python", muster.client_muster.runtime)
        self.assertEqual(self.config.client_guid, muster.client_muster.client_guid)
        self.assertTrue(UUID(muster.frame_guid).int)
        self.assertEqual(7, UUID(muster.frame_guid).version)
        metadata = self.peer.joins[0].metadata
        self.assertEqual(["PY_ARTIFACT", "SCRIPT"], json.loads(metadata["odin.processor.execCaps"]))
        self.assertEqual("Incorporated", metadata["odin.processor.establishment"])
        self.assertEqual("/infra/odin/heist/manhattan", metadata["odin.processor.bizPath"])
        await eventually(lambda: any(f.frame_type == wire.HEARTBEAT for f in self.peer.frames))

    async def test_duplicate_ready_does_not_duplicate_join(self) -> None:
        self.peer.duplicate_ready = True
        await self.processor.start(timeout=2)
        await eventually(lambda: len(self.peer.frames) >= 3)
        self.assertEqual(1, len(self.peer.joins))

    async def test_fatal_admission_rejection_stops_and_is_observable(self) -> None:
        self.peer.join_errors = ["  [!Apoptosis] configured capabilities exceed declaration"]
        with self.assertRaisesRegex(ProcessorRejectedError, "capabilities"):
            await self.processor.start(timeout=2)
        await eventually(lambda: self.peer.active_streams == 0)
        self.assertEqual(1, len(self.peer.joins))
        self.assertIsNone(self.processor.registration)
        self.assertIsInstance(self.processor.last_error, ProcessorRejectedError)

    async def test_ordinary_registration_error_retries_on_same_stream(self) -> None:
        self.peer.join_errors = ["python-test not found"]
        await self.processor.start(timeout=2)
        self.assertEqual(2, len(self.peer.joins))
        self.assertEqual(1, len(self.peer.musters))

    async def test_permission_denied_is_not_retried(self) -> None:
        self.peer.join_status = grpc.StatusCode.PERMISSION_DENIED
        with self.assertRaises(grpc.aio.AioRpcError):
            await self.processor.start(timeout=2)
        self.assertEqual(1, len(self.peer.joins))

    async def test_transient_grpc_join_failure_recovers(self) -> None:
        self.peer.join_status = grpc.StatusCode.UNAVAILABLE
        start = asyncio.create_task(self.processor.start(timeout=2))
        await eventually(lambda: isinstance(self.processor.last_error, grpc.aio.AioRpcError))
        self.peer.join_status = None
        await start
        self.assertGreaterEqual(len(self.peer.joins), 2)
        self.assertEqual(1, len(self.peer.musters))

    async def test_join_deadline_retry_can_recover(self) -> None:
        self.processor = ManhattanProcessor("python-test", self.config, join_timeout_seconds=0.05)
        self.peer.join_delay = 1
        start = asyncio.create_task(self.processor.start(timeout=2))
        await eventually(lambda: self.peer.cancelled_joins >= 1)
        self.peer.join_delay = 0
        await start
        self.assertEqual(1, len(self.peer.musters))

    async def test_control_identity_mismatch_is_terminal(self) -> None:
        await self.processor.start(timeout=2)
        await self.peer.streams[0].put(wire.RemoteProcessControlFrame(
            client_id=self.config.client_id + 1, frame_type=wire.HEARTBEAT,
        ))
        await eventually(lambda: isinstance(self.processor.last_error, ControlProtocolError))
        self.assertIsNone(self.processor.registration)
        self.assertEqual(1, len(self.peer.musters))

    async def test_disconnect_does_not_reconnect_when_disabled(self) -> None:
        self.processor = ManhattanProcessor("python-test", replace(self.config, auto_reconnect=False))
        await self.processor.start(timeout=2)
        await self.peer.streams[0].put(None)
        await eventually(lambda: self.processor.registration is None)
        with self.assertRaises(grpc.aio.AioRpcError):
            await self.processor.wait_registered(timeout=2)
        self.assertEqual(1, len(self.peer.musters))

    async def test_injected_frame_allocator_is_used(self) -> None:
        frame_guid = "019e62b9-62c0-7e08-a9a7-f2df92900005"
        allocator = Mock(spec=UUIDV7GuidAllocator)
        allocator.next_guid.return_value = UUIDGUID.parse(frame_guid)
        self.processor = ManhattanProcessor("python-test", self.config, guid_allocator=allocator)
        await self.processor.start(timeout=2)
        self.assertEqual(frame_guid, self.peer.musters[0].frame_guid)
        await eventually(lambda: any(f.frame_type == wire.HEARTBEAT for f in self.peer.frames))
        self.assertTrue(all(f.frame_guid == frame_guid for f in self.peer.frames))
        await self.peer.streams[0].put(None)
        await eventually(lambda: len(self.peer.musters) == 2)
        self.assertEqual(frame_guid, self.peer.musters[1].frame_guid)
        self.assertGreaterEqual(allocator.next_guid.call_count, 3)

    async def test_reconnect_clears_registration_and_joins_once_per_stream(self) -> None:
        await self.processor.start(timeout=2)
        self.peer.ready_delay = 0.1
        await self.peer.streams[0].put(None)
        await eventually(lambda: self.processor.registration is None)
        registration = await self.processor.wait_registered(timeout=2)
        self.assertEqual(self.config.client_id, registration.client_id)
        self.assertEqual(2, len(self.peer.joins))
        self.assertEqual(2, len(self.peer.musters))
        self.assertEqual(self.peer.musters[0].client_muster, self.peer.musters[1].client_muster)

    async def test_disconnect_cancels_inflight_join_before_rejoin(self) -> None:
        self.peer.join_delay = 1
        start = asyncio.create_task(self.processor.start(timeout=2))
        await eventually(lambda: len(self.peer.joins) == 1)
        self.peer.join_delay = 0
        await self.peer.streams[0].put(None)
        await start
        await eventually(lambda: self.peer.cancelled_joins == 1)
        self.assertEqual(2, len(self.peer.joins))

    async def test_apoptosis_after_registration_stops_background_loop(self) -> None:
        await self.processor.start(timeout=2)
        await self.peer.streams[0].put(wire.RemoteProcessControlFrame(
            client_id=self.config.client_id, frame_type=wire.APOPTOSIS,
            error=wire.ErrorFrame(message="central shutdown"),
        ))
        await eventually(lambda: isinstance(self.processor.last_error, ProcessorRejectedError))
        self.assertIsNone(self.processor.registration)
        with self.assertRaisesRegex(ProcessorRejectedError, "central shutdown"):
            await self.processor.wait_registered(timeout=2)
        self.assertEqual(1, len(self.peer.musters))

    async def test_unsupported_commands_return_correlated_errors(self) -> None:
        await self.processor.start(timeout=2)
        commands = (
            wire.CREATE_REMOTE_PROCESS, wire.VITALIZE_REMOTE_PROCESS, wire.START_REMOTE_PROCESS,
            wire.QUERY_PROCESS_RUNTIME_META, wire.HAS_OWN_PROCESS, wire.CONTAIN_PROCESS,
            wire.SIGNAL_REMOTE_PROCESS,
        )
        expected = set()
        for index, command in enumerate(commands):
            frame_guid = str(uuid4())
            correlation_guid = str(uuid4()) if index % 2 else ""
            expected.add(correlation_guid or frame_guid)
            await self.peer.streams[0].put(wire.RemoteProcessControlFrame(
                frame_guid=frame_guid, correlation_guid=correlation_guid,
                client_id=self.config.client_id, frame_type=command,
            ))
        await eventually(lambda: len([f for f in self.peer.frames if f.frame_type == wire.ERROR]) == len(commands))
        errors = [f for f in self.peer.frames if f.frame_type == wire.ERROR]
        self.assertEqual(expected, {f.correlation_guid for f in errors})
        self.assertTrue(all(f.error.error_code == "UNSUPPORTED_COMMAND" for f in errors))

    async def test_wrong_ready_identity_prevents_registration(self) -> None:
        self.peer.wrong_ready_id = True
        with self.assertRaises(ControlProtocolError):
            await self.processor.start(timeout=2)
        self.assertEqual([], self.peer.joins)

    async def test_wrong_join_identity_never_marks_registered(self) -> None:
        self.peer.wrong_join_id = True
        with self.assertRaises(ControlProtocolError):
            await self.processor.start(timeout=2)
        self.assertIsNone(self.processor.registration)

    async def test_handshake_timeout_without_reconnect_cleans_up(self) -> None:
        self.peer.ready_delay = 1
        self.processor = ManhattanProcessor("python-test", replace(
            self.config, handshake_timeout_seconds=0.02, auto_reconnect=False,
        ))
        with self.assertRaises(TimeoutError):
            await self.processor.start(timeout=2)
        await eventually(lambda: self.peer.active_streams == 0)
        self.assertEqual([], self.peer.joins)

    async def test_start_timeout_cancels_join_and_control(self) -> None:
        self.peer.join_delay = 1
        with self.assertRaises(TimeoutError):
            await self.processor.start(timeout=0.1)
        await eventually(lambda: self.peer.active_streams == 0)
        self.assertIsNone(self.processor.registration)

    async def test_cancelling_start_closes_owned_tasks_and_stream(self) -> None:
        self.peer.join_delay = 1
        start = asyncio.create_task(self.processor.start(timeout=2))
        await eventually(lambda: bool(self.peer.joins))
        start.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await start
        await eventually(lambda: self.peer.active_streams == 0)
        self.assertIsNone(self.processor.registration)
        self.peer.join_delay = 0
        await self.processor.start(timeout=2)

    async def test_replaced_session_on_existing_stream_is_rejected(self) -> None:
        await self.processor.start(timeout=2)
        await self.peer.streams[0].put(wire.RemoteProcessControlFrame(
            client_id=self.config.client_id, frame_type=wire.CLIENT_READY,
            client_ready=wire.ClientReady(client_id=self.config.client_id, session_guid=str(uuid4())),
        ))
        await eventually(lambda: isinstance(self.processor.last_error, ControlProtocolError))
        self.assertEqual(1, len(self.peer.joins))

    async def test_invalid_frame_allocator_fails_without_joining(self) -> None:
        allocator = Mock(spec=UUIDV7GuidAllocator)
        allocator.next_guid.return_value = UUIDGUID.parse("00000000-0000-0000-0000-000000000000")
        self.processor = ManhattanProcessor("python-test", self.config, guid_allocator=allocator)
        with self.assertRaises(ValueError):
            await self.processor.start(timeout=2)
        self.assertEqual([], self.peer.joins)

    async def test_repeated_start_rejected_and_explicit_restart_supported(self) -> None:
        await self.processor.start(timeout=2)
        with self.assertRaisesRegex(RuntimeError, "already started"):
            await self.processor.start(timeout=2)
        await self.processor.stop()
        await eventually(lambda: self.peer.active_streams == 0)
        self.assertIsNone(self.processor.registration)
        await self.processor.start(timeout=2)
        self.assertEqual(2, len(self.peer.joins))
