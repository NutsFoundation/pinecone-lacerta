import asyncio
import json
import logging
from uuid import UUID

from heist.artifact.api.models import ArtifactContext, ArtifactRef, ExecutionMode, PreparedArtifact, RuntimeConfig, positive_seconds
from heist.artifact.runtime.execution import ArtifactExecution
from heist.artifact.store.cache import ArtifactStore
from heist.artifact.store.source import ArtifactObjectReader
from heist.scheme import SchemeSnapshot
from pinecone.util.guid import GuidAllocator, UUIDV7GuidAllocator
from pinecone.logging import context_logger
from pinecone.logging.context import clean_context


class ArtifactRuntime:
    def __init__(
        self, config: RuntimeConfig, *, guid_allocator: GuidAllocator | None = None,
        logger=None, object_readers: tuple[ArtifactObjectReader, ...] = (),
    ) -> None:
        self.config = config
        self.guid_allocator = guid_allocator if guid_allocator is not None else UUIDV7GuidAllocator()
        self.logger = logger if logger is not None else logging.getLogger(__name__)
        self.store = ArtifactStore(config, readers=object_readers)
        self._slots = asyncio.Semaphore(config.max_concurrency)
        self._executions: dict[str, ArtifactExecution] = {}
        self._prepared: dict[str, PreparedArtifact] = {}
        self._closed = False

    async def prepare(self, reference: ArtifactRef) -> PreparedArtifact:
        if self._closed:
            raise RuntimeError("Artifact runtime is closed")
        prepared = await self.store.prepare(reference)
        self._prepared[prepared.sha256] = prepared
        return prepared

    async def start(
        self, artifact: PreparedArtifact, *, entry: str = "main", mode: ExecutionMode,
        arguments: dict | None = None, services: object | None = None, timeout_seconds: float | None = None,
        log_context: dict | None = None,
        scheme: SchemeSnapshot | None = None,
    ) -> ArtifactExecution:
        if self._closed:
            raise RuntimeError("Artifact runtime is closed")
        if self._prepared.get(artifact.sha256) != artifact:
            raise ValueError("Artifact must be prepared by this runtime")
        mode = ExecutionMode(mode)
        artifact.entry(entry)
        if mode == ExecutionMode.Subprocess and services is not None:
            raise ValueError("Host services cannot cross the subprocess boundary")
        if timeout_seconds is not None:
            positive_seconds(timeout_seconds)
        for old_guid,old in tuple(self._executions.items()):
            if old.result is not None:self._executions.pop(old_guid,None)
        if len(self._executions) >= self.config.max_records:
            raise RuntimeError("Artifact execution record limit reached; forget completed executions explicitly")
        payload = json.dumps(arguments if arguments is not None else {}, allow_nan=False)
        if scheme is not None:
            if not isinstance(scheme, SchemeSnapshot):
                raise TypeError("scheme must be a SchemeSnapshot or None")
            scheme = SchemeSnapshot.from_dict(scheme.to_dict())
        if len(payload.encode("utf-8")) > 256 * 1024 or not isinstance(arguments if arguments is not None else {}, dict):
            raise ValueError("Artifact arguments must be a JSON object of at most 256 KiB")
        guid = str(self.guid_allocator.next_guid())
        if not UUID(guid).int or guid in self._executions:
            raise ValueError("Execution allocator returned a zero or duplicate GUID")
        identity = {**clean_context(log_context), "execution_guid": guid}
        context = ArtifactContext(guid, json.loads(payload), context_logger(self.logger, **identity),
                                  services=services, log_context=identity, scheme=scheme)
        execution = ArtifactExecution(artifact, entry, mode, context, self.config, self._slots, timeout_seconds)
        self._executions[guid] = execution
        execution._task.add_done_callback(lambda task:self._executions.pop(guid,None) if execution.result is not None else None)
        return execution

    def forget(self, execution_guid: str) -> None:
        execution = self._executions.get(execution_guid)
        if execution is None:return
        if execution.result is None:
            raise RuntimeError("Cannot forget an active execution")
        del self._executions[execution_guid]

    async def close(self) -> None:
        self._closed = True
        results = await asyncio.gather(
            *(execution.stop() for execution in self._executions.values()), return_exceptions=True,
        )
        failures = [result for result in results if isinstance(result, BaseException)]
        if failures:
            raise RuntimeError(f"Artifact runtime still has unresponsive executions: {failures}")

    async def __aenter__(self) -> "ArtifactRuntime":
        return self

    async def __aexit__(self, *args) -> None:
        await self.close()
