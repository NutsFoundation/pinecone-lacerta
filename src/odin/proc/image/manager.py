import asyncio
from dataclasses import replace
from uuid import UUID

from odin.proc.image.contracts import ProcessCommand, ProcessHandle, ProcessImage
from pinecone.util.guid import GuidAllocator, UUIDV7GuidAllocator


class ProcessImageManager:
    def __init__(
        self, images: tuple[ProcessImage, ...], *, guid_allocator: GuidAllocator | None = None,
        max_records: int = 1024,
    ) -> None:
        if not images or type(max_records) is not int or max_records <= 0:
            raise ValueError("Images and a positive record limit are required")
        self.images = images
        self.guid_allocator = guid_allocator if guid_allocator is not None else UUIDV7GuidAllocator()
        self.max_records = max_records
        self._records: dict[str, tuple[ProcessCommand, asyncio.Task[ProcessHandle]]] = {}
        self._requests: dict[str, str] = {}
        self._closed = False
        self.accepting = True

    def resume(self) -> None:
        if self._closed:
            raise RuntimeError("Process image manager is closed")
        self.accepting = True

    async def create(self, command: ProcessCommand, request_guid: str) -> ProcessHandle:
        if not self.accepting or self._closed:
            raise RuntimeError("Process image manager is not accepting execution")
        previous_pid = self._requests.get(request_guid)
        if previous_pid and command.pid and command.pid != previous_pid:
            raise ValueError("Command frame GUID already refers to a different Hydra PID")
        pid = command.pid or self._requests.get(request_guid)
        if not pid:
            if len(self._records) >= self.max_records:
                raise RuntimeError("Process record limit reached")
            pid = str(self.guid_allocator.next_guid())
            if pid in self._records:
                raise ValueError("Process allocator returned a duplicate GUID")
        if not UUID(pid).int:
            raise ValueError("Hydra PID must be a nonzero UUID")
        command = replace(command, pid=pid)
        existing = self._records.get(pid)
        if existing is not None:
            if existing[0] != command:
                raise ValueError("Hydra PID already belongs to a different process command")
            return await asyncio.shield(existing[1])
        if len(self._records) >= self.max_records:
            raise RuntimeError("Process record limit reached")
        matches = [image for image in self.images if image.supports(command)]
        if len(matches) != 1:
            raise ValueError("Process image is unsupported or ambiguous")
        task = asyncio.create_task(matches[0].create(command), name=f"odin-image:{pid}")
        task.add_done_callback(lambda finished: finished.exception() if not finished.cancelled() else None)
        self._records[pid] = (command, task)
        self._requests[request_guid] = pid
        return await asyncio.shield(task)

    def contains(self, pid: str) -> bool:
        item = self._records.get(pid)
        return item is not None and item[1].done() and not item[1].cancelled() and item[1].exception() is None

    async def get(self, pid: str) -> ProcessHandle:
        if pid not in self._records:
            raise LookupError(f"No owned Hydra process: {pid}")
        return await asyncio.shield(self._records[pid][1])

    def forget(self, pid: str) -> None:
        _, task = self._records[pid]
        if not task.done() or (not task.cancelled() and task.exception() is None and not task.result().snapshot().terminal):
            raise RuntimeError("Cannot forget an active process")
        if not task.cancelled() and task.exception() is None:
            task.result().release()
        del self._records[pid]
        self._requests = {key: value for key, value in self._requests.items() if value != pid}

    async def stop_all(self) -> None:
        self.accepting = False
        handles = await asyncio.gather(*(item[1] for item in self._records.values()), return_exceptions=True)
        results = await asyncio.gather(*(
            handle.signal("SIGKILL", 1) for handle in handles if not isinstance(handle, BaseException)
        ), return_exceptions=True)
        if any(isinstance(item, BaseException) for item in results):
            raise RuntimeError("Failed to reap one or more image executions")

    async def close(self) -> None:
        self._closed = True
        await self.stop_all()
