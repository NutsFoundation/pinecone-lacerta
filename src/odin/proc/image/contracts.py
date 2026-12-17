from dataclasses import dataclass
from typing import Protocol

from odin.proc.image.scenario import TaskInstantiationScenario


@dataclass(frozen=True)
class ProcessCommand:
    pid: str
    name: str
    image_address: str
    arguments: tuple[str, ...] = ()
    environment: tuple[tuple[str, str], ...] = ()
    working_directory: str = ""

    @property
    def instantiation_scenario(self) -> TaskInstantiationScenario | None:
        return TaskInstantiationScenario.from_environment(self.environment, required=False)

    def require_instantiation_scenario(self) -> TaskInstantiationScenario:
        return TaskInstantiationScenario.from_environment(self.environment)


@dataclass(frozen=True)
class ProcessSnapshot:
    pid: str
    status: str
    start_time_millis: int = 0
    finish_time_millis: int = 0
    exit_code: int = 0
    message: str = ""
    termination_status: str = ""

    @property
    def terminal(self) -> bool:
        return self.status in ("Terminated", "Error")


class ProcessHandle(Protocol):
    def snapshot(self) -> ProcessSnapshot: ...
    async def start(self) -> None: ...
    async def wait(self) -> ProcessSnapshot: ...
    async def signal(self, name: str, grace_seconds: float) -> ProcessSnapshot: ...
    def release(self) -> None: ...


class ProcessImage(Protocol):
    def supports(self, command: ProcessCommand) -> bool: ...
    async def create(self, command: ProcessCommand) -> ProcessHandle: ...
