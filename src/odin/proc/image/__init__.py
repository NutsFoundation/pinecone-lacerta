"""Odin image contracts. Concrete images are supplied by their owning domains."""

from odin.proc.image.contracts import ProcessCommand, ProcessHandle, ProcessImage, ProcessSnapshot
from odin.proc.image.manager import ProcessImageManager

__all__ = ["ProcessCommand", "ProcessHandle", "ProcessImage", "ProcessSnapshot", "ProcessImageManager"]
