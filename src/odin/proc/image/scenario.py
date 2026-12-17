"""Odin-owned instantiation context carried in the process environment."""
from collections.abc import Iterable, Mapping
from enum import Enum


INSTANTIATION_SCENARIO_ENV = "ODIN_TASK_INSTANTIATION_SCENARIO"


class TaskInstantiationScenario(str, Enum):
    DEBUG = "DEBUG"
    PRODUCTION = "PRODUCTION"

    @classmethod
    def from_environment(
        cls, environment: Mapping[str, str] | Iterable[tuple[str, str]], *, required: bool = True,
    ) -> "TaskInstantiationScenario | None":
        items = environment.items() if isinstance(environment, Mapping) else environment
        values = [value for name, value in items if name == INSTANTIATION_SCENARIO_ENV]
        if not values and not required:
            return None
        if len(values) != 1:
            raise ValueError("Expected one Odin task instantiation scenario")
        return cls(values[0])
