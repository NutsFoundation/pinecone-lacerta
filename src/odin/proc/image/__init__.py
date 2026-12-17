"""Odin image contracts. Concrete images are supplied by their owning domains."""

from odin.proc.image.contracts import ProcessCommand, ProcessHandle, ProcessImage, ProcessSnapshot
from odin.proc.image.manager import ProcessImageManager
from odin.proc.image.scenario import INSTANTIATION_SCENARIO_ENV, TaskInstantiationScenario

__all__ = ["ProcessCommand", "ProcessHandle", "ProcessImage", "ProcessSnapshot", "ProcessImageManager",
           "INSTANTIATION_SCENARIO_ENV", "TaskInstantiationScenario"]
