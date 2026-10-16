import asyncio
import importlib.util
from importlib.metadata import EntryPoint
import inspect
import sys
import threading
import traceback
from typing import Awaitable, Callable

from heist.artifact.api.models import ArtifactContext, PreparedArtifact
from heist.artifact.store.wheel import ENTRY_GROUP


_lock = threading.RLock()
_pinned: dict[str, tuple[str, str]] = {}


def load_entry(artifact: PreparedArtifact, entry: str) -> Callable[[ArtifactContext], Awaitable[int | None]]:
    value = artifact.entry(entry)
    with _lock:
        identity = (artifact.sha256, str(artifact.site))
        for name in artifact.top_levels:
            pinned = _pinned.get(name)
            if pinned is not None and pinned != identity:
                raise ValueError(f"Artifact module already pinned to another version/location: {name}")
            if pinned is None and (name in sys.modules or importlib.util.find_spec(name) is not None):
                raise ValueError(f"Artifact would shadow a host module: {name}")
        # Imports and later resource access need this mount for the interpreter lifetime.
        for name in artifact.top_levels:
            _pinned[name] = identity
        if str(artifact.site) not in sys.path:
            sys.path.append(str(artifact.site))
        function = EntryPoint(entry, value, ENTRY_GROUP).load()
        if not inspect.iscoroutinefunction(function):
            raise TypeError("Artifact entry must be async def main(context)")
        inspect.signature(function).bind(None)
        return function


async def invoke(function: Callable, context: ArtifactContext) -> tuple[int, str]:
    try:
        result = await function(context)
        if result is None:
            return 0, ""
        if type(result) is not int or not 0 <= result <= 255:
            raise ValueError("Artifact entry must return None or an exit code in [0, 255]")
        return result, "" if result == 0 else f"Artifact returned exit code {result}"
    except BaseException as exc:
        if isinstance(exc, asyncio.CancelledError):
            raise
        return 1, "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-32768:]
