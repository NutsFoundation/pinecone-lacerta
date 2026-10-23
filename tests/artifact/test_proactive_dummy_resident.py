import asyncio
from uuid import uuid4

from heist.architecture.arch_heist import ArchHeist
from heist.manhattan.client import ManhattanClient
from heist.manhattan.models import HeistInstanceStatus, HeistTaskDeclaration
from heist.manhattan.processor import ManhattanProcessor
from heist.manhattan.processor.artifact_image import PythonArtifactImage
from heist.registry.heist_registry import HeistRegistry
from heist.resident.resident_heistotron import ResidentHeistotron
from odin.proc.config import GrpcControlConfig
from odin.protocol.generated import remote_process_lifecycle_pb2 as wire
from pinecone.service.identity import ServiceIdentity
from tests.odin.grpc_peer import OdinPeer, eventually


SERVICE_GUID = "019e62b9-62c0-7e08-a9a7-f2df92900002"
RUNTIME_GUID = "019e62b9-62c0-7e08-a9a7-f2df92900006"
TASK_GUID = "019e62b9-62c0-7e08-a9a7-f2df92900007"
ROOT_GUID = "019e62b9-62c0-7e08-a9a7-f2df92900008"


class ProactiveDummyResidentHeist(ArchHeist):
    @classmethod
    def heist_name(cls) -> str:
        return "proactive_dummy_resident"


class ResidentManhattanTransport:
    """Observable Manhattan SDK transport for the local minimum-system test."""

    def __init__(self) -> None:
        self.task: dict | None = None
        self.posts: list[tuple[str, dict]] = []
        self.instance_reports: list[dict] = []

    async def get(self, url: str, params: dict | None = None):
        if url.endswith("/api/v2/heist/task/get-by-guid"):
            assert params == {"guid": TASK_GUID}
            return {"code": 200, "data": {**self.task, "appliedSchemeGuid": None}}
        assert url.endswith("/api/manhattan/heist/sdk/tasks/resident")
        assert params == {"serviceGuid": SERVICE_GUID, "page": 1, "limit": 1}
        records = [] if self.task is None else [self.task]
        return {"code": 200, "data": {"total": len(records), "records": records}}

    async def post(self, url: str, body: dict):
        self.posts.append((url, body))
        if url.endswith("/api/v2/heist/task/resident/register"):
            assert body["policy"] == "upsert"
            self.task = {
                "guid": TASK_GUID,
                "name": body["name"],
                "heistCode": body["heistCode"],
                "kernelObjectGuid": body["kernelObjectGuid"],
                "objectType": body["objectType"],
                "dispatchMode": body["dispatchMode"],
                "scale": body["scale"],
                "execArch": body["execArch"],
                "imageAddress": body["imageAddress"],
                "description": body["description"],
                "enable": body["enable"],
            }
            return {"code": 200, "data": {"task": self.task, "created": True, "updated": False}}
        if url.endswith("/instance-root/start"):
            return {"accepted": True, "eventId": body["eventId"], "insRootGuid": ROOT_GUID}
        if url.endswith("/report/instance"):
            self.instance_reports.append(body)
            return {"accepted": True, "eventId": body["eventId"]}
        raise AssertionError(url)


def test_proactive_dummy_resident_registers_dispatches_and_finishes(runtime, wheel_factory):
    ref = wheel_factory(
        """import asyncio

async def main(context):
    print("proactive_dummy_resident: started", flush=True)
    await asyncio.sleep(30)
    print("proactive_dummy_resident: finished", flush=True)
    return 0
""",
        name="proactive_dummy_resident",
    )

    async def run() -> None:
        transport = ResidentManhattanTransport()
        identity = ServiceIdentity(
            service_guid=SERVICE_GUID,
            runtime_guid=RUNTIME_GUID,
            service_name="Zeus",
        )
        manhattan = ManhattanClient("http://manhattan.test", transport=transport)
        registry = HeistRegistry()
        registry.register(ProactiveDummyResidentHeist)
        heistotron = ResidentHeistotron(identity, registry, manhattan)
        peer = OdinPeer()
        port = await peer.start()
        config = GrpcControlConfig(
            "127.0.0.1",
            port,
            61001,
            "019e62b9-62c0-7e08-a9a7-f2df92900001",
            "/tests/artifact/proactive-dummy-resident",
            insecure=True,
            heartbeat_interval_seconds=0.03,
            reconnect_initial_seconds=0.02,
            reconnect_max_seconds=0.05,
        )
        processor = ManhattanProcessor(
            "proactive-dummy-resident",
            config,
            images=(PythonArtifactImage(runtime, manhattan=manhattan),),
        )

        try:
            registration = await heistotron.register_local_tasks(
                [HeistTaskDeclaration(
                    heist_name="proactive_dummy_resident",
                    heist_code="proactive-dummy-resident",
                    dispatch_mode="Resident",
                    image_address=ref.source,
                )],
                policy="upsert",
            )
            assert len(registration) == 1
            task = registration[0].task
            assert registration[0].created is True
            assert task.dispatch_mode == "Resident"
            assert task.scale == "py_mini"
            assert task.exec_arch == "PY_ARTIFACT"

            synchronization = await heistotron.synchronize(page_size=1)
            assert synchronization.discovered == 1
            assert synchronization.reported == ("proactive_dummy_resident",)

            await processor.start(timeout=3)
            assert len(peer.joins) == 1
            assert peer.joins[0].metadata["odin.processor.runtime"] == "python"

            async def send(kind: int, **fields):
                frame_guid = str(uuid4())
                await peer.streams[0].put(wire.RemoteProcessControlFrame(
                    frame_guid=frame_guid,
                    client_id=config.client_id,
                    frame_type=kind,
                    **fields,
                ))
                await eventually(
                    lambda: any(frame.correlation_guid == frame_guid for frame in peer.frames),
                    timeout=5,
                )
                return next(frame for frame in peer.frames if frame.correlation_guid == frame_guid)

            arguments = (
                f"--artifact.sha256={ref.sha256}",
                "--artifact.entry=main",
                f"--heistTaskGuid={task.task_guid}",
                f"--insRootGuid={ROOT_GUID}",
                "--foremanInstanceName=proactive_dummy_resident",
            )
            created = await send(
                wire.CREATE_REMOTE_PROCESS,
                uprocess_mirror=wire.UProcessMirror(
                    process_name="proactive_dummy_resident",
                    image_path=ref.source,
                    arguments=arguments,
                ),
            )
            assert created.command_result.success
            assert created.command_result.process_runtime_meta.status == "Created"
            pid = created.command_result.process_runtime_meta.pid

            started = await send(
                wire.START_REMOTE_PROCESS,
                process_id=wire.ProcessId(pid=pid),
            )
            assert started.command_result.success
            assert started.command_result.process_runtime_meta.status == "Activated"
            await heistotron.report_status(task.task_guid, HeistInstanceStatus.RUNNING)

            await eventually(
                lambda: any(
                    frame.frame_type == wire.PROCESS_TERMINATED
                    and frame.process_runtime_meta.pid == pid
                    for frame in peer.frames
                ),
                timeout=40,
            )
            terminated = next(
                frame for frame in peer.frames
                if frame.frame_type == wire.PROCESS_TERMINATED
                and frame.process_runtime_meta.pid == pid
            )
            assert terminated.process_runtime_meta.status == "Terminated"
            assert terminated.process_runtime_meta.exit_code == 0
            assert terminated.process_runtime_meta.termination_status == "Expected"
            await heistotron.report_status(
                task.task_guid,
                HeistInstanceStatus.FINISHED,
                exit_code=terminated.process_runtime_meta.exit_code,
            )

            report_statuses = [report["status"] for report in transport.instance_reports]
            assert report_statuses == [
                HeistInstanceStatus.REGISTERED,
                HeistInstanceStatus.RUNNING,
                HeistInstanceStatus.FINISHED,
            ]
            assert all(report["heistTaskGuid"] == TASK_GUID for report in transport.instance_reports)
        finally:
            await processor.stop()
            await runtime.close()
            await peer.stop()

    asyncio.run(run())
