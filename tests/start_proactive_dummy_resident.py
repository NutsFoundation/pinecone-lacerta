"""Run the real Python Resident Heist smoke flow against local Shadow services.

Run from the pinecone-lacerta project root:

    .venv\Scripts\python.exe tests\start_proactive_dummy_resident.py

The script intentionally uses the existing Manhattan task and processor contracts:
the Host registers the Resident task, starts the Python processor session, pulls
the Wheel locally, executes it, and reports the instance lifecycle to Manhattan.
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import sys
from typing import NoReturn


PROJECT_ROOT = Path(__file__).parents[1]
SOURCE_ROOT = PROJECT_ROOT / "src"
if SOURCE_ROOT.is_dir():
    sys.path.insert(0, str(SOURCE_ROOT))

from heist.architecture.arch_heist import ArchHeist
from heist.artifact import ArtifactRef, ArtifactRuntime, ExecutionMode, RuntimeConfig
from heist.manhattan.client import ManhattanClient
from heist.manhattan.models import HeistInstanceStatus, HeistTaskDeclaration
from heist.manhattan.processor import ManhattanProcessor
from heist.manhattan.processor.artifact_image import PythonArtifactImage
from heist.registry.heist_registry import HeistRegistry
from heist.heistotron.heistotron import Heistotron
from odin.proc.config import GrpcControlConfig
from pinecone.service.identity import ServiceIdentity
from pinecone.util.guid import UUIDV7GuidAllocator


DEFAULT_WHEEL = (
    "http://b-serverwolf:9331/titan/s3/root_hypha/mnt/this/EnderChest/G/harald/"
    "heists/py-dummy/dist/py_dummy-0.1.0-py3-none-any.whl"
)
DEFAULT_SHA256 = "258223cfec0f8edc8e498a1daf8f906dc31f00145cf9dd3d5b4a210873bcd5dc"
DEFAULT_SERVICE_GUID = "019e62b9-62c0-7e08-a9a7-f2df92900002"
DEFAULT_RUNTIME_GUID = "019e62b9-62c0-7e08-a9a7-f2df92900006"
DEFAULT_PROCESSOR_NAME = "b-ser-lizard-king-trident"


class ProactiveDummyResidentHeist(ArchHeist):
    @classmethod
    def heist_name(cls) -> str:
        return "proactive_dummy_resident"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the real proactive_dummy_resident Python Resident Heist flow."
    )
    parser.add_argument("--manhattan", default="http://127.0.0.1:5082")
    parser.add_argument("--odin-host", default="127.0.0.1")
    parser.add_argument("--odin-port", type=int, default=5888)
    parser.add_argument("--processor-name", default=DEFAULT_PROCESSOR_NAME)
    parser.add_argument("--service-guid", default=DEFAULT_SERVICE_GUID)
    parser.add_argument("--runtime-guid", default=DEFAULT_RUNTIME_GUID)
    parser.add_argument("--client-id", type=int, default=61003)
    parser.add_argument("--wheel", default=DEFAULT_WHEEL)
    parser.add_argument("--sha256", default=DEFAULT_SHA256)
    parser.add_argument("--cache-root", type=Path, default=PROJECT_ROOT / "build/real-artifact-cache")
    parser.add_argument("--work-root", type=Path, default=PROJECT_ROOT / "build/real-artifact-work")
    parser.add_argument("--startup-timeout", type=float, default=30)
    return parser.parse_args()


async def heartbeat_loop(heistotron: ResidentHeistotron, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=5)
        except asyncio.TimeoutError:
            await heistotron.heartbeat()


async def run(args: argparse.Namespace) -> int:
    identity = ServiceIdentity(args.service_guid, args.runtime_guid, "Zeus")
    manhattan = ManhattanClient(args.manhattan)
    registry = HeistRegistry()
    registry.register(ProactiveDummyResidentHeist)
    heistotron = Heistotron(identity, registry, manhattan)

    allocator = UUIDV7GuidAllocator()
    control = GrpcControlConfig(
        args.odin_host,
        args.odin_port,
        args.client_id,
        str(allocator.next_guid()),
        "/b-ser-lizard-king/trident",
        insecure=True,
        heartbeat_interval_seconds=1,
        reconnect_initial_seconds=0.5,
        reconnect_max_seconds=2,
    )

    declaration = HeistTaskDeclaration(
        heist_name="proactive_dummy_resident",
        heist_code="proactive-dummy-resident",
        dispatch_mode="Resident",
        image_address=args.wheel,
        description="Python Resident Heist real smoke test",
    )

    processor: ManhattanProcessor | None = None
    task = None
    running_reported = False
    heartbeat_stop = asyncio.Event()
    heartbeat_task: asyncio.Task[None] | None = None

    async with ArtifactRuntime(
        RuntimeConfig(args.cache_root, args.work_root, download_timeout_seconds=60)
    ) as runtime:
        processor = ManhattanProcessor(
            args.processor_name,
            control,
            images=(PythonArtifactImage(runtime, manhattan=manhattan),),
        )
        try:
            registration = (await heistotron.register_local_tasks(
                [declaration],
                policy="upsert",
            ))[0]
            task = registration.task
            print(
                "REGISTERED_TASK "
                f"guid={task.task_guid} created={registration.created} updated={registration.updated} "
                f"dispatch={task.dispatch_mode} scale={task.scale} execArch={task.exec_arch}",
                flush=True,
            )

            synchronization = await heistotron.synchronize(page_size=1)
            print(
                f"SYNCHRONIZED discovered={synchronization.discovered} "
                f"reported={synchronization.reported}",
                flush=True,
            )

            processor_registration = await processor.start(timeout=args.startup_timeout)
            print(
                f"PROCESSOR_REGISTERED guid={processor_registration.guid} "
                f"clientId={control.client_id}",
                flush=True,
            )

            prepared = await runtime.prepare(ArtifactRef(args.wheel, args.sha256))
            print(
                f"ARTIFACT_PREPARED name={prepared.name} version={prepared.version} "
                f"site={prepared.site}",
                flush=True,
            )

            await heistotron.report_status(task.task_guid, HeistInstanceStatus.RUNNING)
            running_reported = True
            heartbeat_task = asyncio.create_task(heartbeat_loop(heistotron, heartbeat_stop))

            execution = await runtime.start(
                prepared,
                entry="main",
                mode=ExecutionMode.Subprocess,
            )
            await execution.wait_started()
            print(
                f"ARTIFACT_STARTED executionGuid={execution.guid} osPid={execution.os_pid}",
                flush=True,
            )
            result = await execution.wait()
            print(
                f"ARTIFACT_FINISHED reason={result.reason.value} exitCode={result.exit_code} "
                f"osPid={result.os_pid} error={result.error!r}",
                flush=True,
            )

            terminal = (
                HeistInstanceStatus.FINISHED
                if result.reason.value == "Completed"
                else HeistInstanceStatus.FAILED
            )
            await heistotron.report_status(
                task.task_guid,
                terminal,
                exit_code=result.exit_code,
                error_status=None if terminal == HeistInstanceStatus.FINISHED else result.reason.value,
                error_message=result.error or None,
            )
            running_reported = False
            print(f"REPORTED_TERMINAL status={terminal}", flush=True)
            return 0 if terminal == HeistInstanceStatus.FINISHED else 1
        except Exception as error:
            if running_reported and task is not None:
                try:
                    await heistotron.report_status(
                        task.task_guid,
                        HeistInstanceStatus.FAILED,
                        error_status=type(error).__name__,
                        error_message=str(error),
                    )
                except Exception as report_error:
                    print(f"FAILED_STATUS_REPORT_ERROR {report_error!r}", file=sys.stderr)
            raise
        finally:
            heartbeat_stop.set()
            if heartbeat_task is not None:
                await asyncio.gather(heartbeat_task, return_exceptions=True)
            await processor.stop()
            print("PROCESSOR_STOPPED", flush=True)


def main() -> NoReturn:
    try:
        raise SystemExit(asyncio.run(run(parse_args())))
    except KeyboardInterrupt:
        raise SystemExit(130)


if __name__ == "__main__":
    main()
