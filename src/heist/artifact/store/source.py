from typing import BinaryIO, Protocol


class ArtifactObjectReader(Protocol):
    """Host-provided reader for non-HTTP artifact addresses such as red:// or uofs://."""

    def supports(self, address: str) -> bool: ...

    def read(self, address: str) -> BinaryIO: ...
