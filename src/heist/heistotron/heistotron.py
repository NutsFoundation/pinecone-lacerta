from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Callable

from heist.architecture.arch_heistotron import ArchHeistotron
from heist.manhattan.client import ManhattanClient
from heist.manhattan.models import (
    HeistInstanceStatus,
    HeistRegistration,
    HeistTask,
    HeistTaskDeclaration,
    ResidentHandle,
    ResidentSynchronization,
    ResidentTask,
    instance_name,
)
from heist.registry.heist_registry import HeistRegistry
from pinecone.service.identity import ServiceIdentity

if TYPE_CHECKING:
    from heist.artifact.api.models import ArtifactResult, ExecutionMode, PreparedArtifact
    from heist.artifact.runtime.host import ArtifactRuntime


class Heistotron(ArchHeistotron):
    def __init__(
        self,
        identity: ServiceIdentity,
        registry: HeistRegistry,
        manhattan: ManhattanClient,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.identity = identity
        self.registry = registry
        self.manhattan = manhattan
        self.clock = clock or datetime.now
        self._handles: dict[str, ResidentHandle] = {}
        self._tasks: dict[str, ResidentTask] = {}
        self._reported_status: set[tuple[str, str]] = set()

    async def register_local_tasks(
        self,
        declarations: tuple[HeistTaskDeclaration, ...] | list[HeistTaskDeclaration],
        policy: str = "ignore",
    ) -> tuple[HeistRegistration, ...]:
        """Register all local Heists through the Host-owned Manhattan client."""
        return tuple(
            [
                await self.manhattan.register_task(self.identity, declaration, policy)
                for declaration in declarations
            ]
        )

    async def synchronize(self, page_size: int = 100) -> ResidentSynchronization:
        discovered = 0
        reported: list[str] = []
        missing: list[str] = []
        disabled: list[str] = []

        async for task in self.manhattan.iter_resident_tasks(
            self.identity.service_guid,
            page_size=page_size,
        ):
            discovered += 1
            if not task.enable:
                disabled.append(task.heist_name)
                continue
            if self.registry.get(task.heist_name) is None:
                missing.append(task.heist_name)
                continue
            self._tasks[task.task_guid] = task
            handle = await self._handle(task)
            report_key = (task.task_guid, HeistInstanceStatus.REGISTERED)
            if report_key not in self._reported_status:
                await self.manhattan.report_registered(
                    self.identity,
                    task,
                    handle.ins_root_guid,
                    handle.instance_name,
                )
                self._reported_status.add(report_key)
                reported.append(task.heist_name)

        return ResidentSynchronization(
            discovered=discovered,
            reported=tuple(reported),
            missing=tuple(missing),
            disabled=tuple(disabled),
        )

    async def report_status(
        self,
        task_guid: str,
        status: str,
        *,
        exit_code: int | None = None,
        error_status: str | None = None,
        error_message: str | None = None,
    ) -> None:
        task = self._tasks.get(task_guid)
        handle = self._handles.get(task_guid)
        if task is None or handle is None:
            raise KeyError(f"Resident Heist is not synchronized: {task_guid}")
        await self.manhattan.report_instance(
            self.identity,
            task,
            handle.ins_root_guid,
            handle.instance_name,
            status,
            exit_code=exit_code,
            error_status=error_status,
            error_message=error_message,
        )
        self._reported_status.add((task_guid, status))

    async def heartbeat(self) -> int:
        count = 0
        for task_guid, task in tuple(self._tasks.items()):
            handle = self._handles.get(task_guid)
            if handle is None:
                continue
            await self.manhattan.heartbeat(
                self.identity,
                task,
                handle.ins_root_guid,
                handle.instance_name,
            )
            count += 1
        return count

    async def execute_ephemeral(
        self,
        task: HeistTask,
        runtime: "ArtifactRuntime",
        artifact: "PreparedArtifact",
        *,
        entry: str = "main",
        mode: "ExecutionMode",
        arguments: dict | None = None,
        timeout_seconds: float | None = None,
    ) -> "ArtifactResult":
        """Run one local Ephemeral Heist through the standard instance protocol.

        The host owns the OS process, while Manhattan owns the Heist instance
        record. Resident tasks intentionally cannot enter this path.
        """
        if task.dispatch_mode.lower() != "ephemeral":
            raise ValueError("Only Ephemeral Heist tasks can be locally executed")
        if not task.task_guid or not task.heist_name:
            raise ValueError("Ephemeral Heist task must have task_guid and heist_name")

        ins_root_guid = await self.manhattan.start_instance_root(self.identity, task.heist_name)
        execution = None
        instance = instance_name(task.heist_name, self.clock())
        try:
            await self.manhattan.report_instance(
                self.identity, task, ins_root_guid, instance, HeistInstanceStatus.REGISTERED,
            )
            execution = await runtime.start(
                artifact,
                entry=entry,
                mode=mode,
                arguments=arguments,
                timeout_seconds=timeout_seconds,
            )
            try:
                await execution.wait_started()
            except RuntimeError:
                # Initialization failures still need a terminal Manhattan state.
                result = await execution.wait()
            else:
                await self.manhattan.report_instance(
                    self.identity, task, ins_root_guid, instance, HeistInstanceStatus.RUNNING,
                    image_address=task.image_address or None,
                )
                result = await execution.wait()

            await self.manhattan.report_instance(
                self.identity,
                task,
                ins_root_guid,
                instance,
                self._status_for_result(result),
                image_address=task.image_address or None,
                exit_code=result.exit_code,
                error_status=result.reason.value if result.reason.value != "Completed" else None,
                error_message=result.error or None,
            )
            return result
        except BaseException:
            # The execution object remains owned by ArtifactRuntime. The caller
            # can still stop/kill it and publish the resulting terminal state.
            raise

    def _status_for_result(self, result: "ArtifactResult") -> str:
        from heist.artifact.api.models import TerminationReason

        if result.reason == TerminationReason.Completed:
            return HeistInstanceStatus.FINISHED
        if result.reason in {TerminationReason.Cancelled, TerminationReason.Killed}:
            return HeistInstanceStatus.KILLED
        return HeistInstanceStatus.FAILED

    async def _handle(self, task: ResidentTask) -> ResidentHandle:
        found = self._handles.get(task.task_guid)
        if found is not None:
            return found
        ins_root_guid = await self.manhattan.start_instance_root(self.identity, task.heist_name)
        handle = ResidentHandle(
            task_guid=task.task_guid,
            heist_name=task.heist_name,
            ins_root_guid=ins_root_guid,
            instance_name=instance_name(task.heist_name, self.clock()),
        )
        self._handles[task.task_guid] = handle
        return handle


# Compatibility export for callers that still import the old mode-specific name.
ResidentHeistotron = Heistotron
