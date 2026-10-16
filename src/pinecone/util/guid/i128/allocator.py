import logging
from threading import Lock
import uuid

import uuid6

from pinecone.util.guid.i128.guid import UUIDGUID


_UUID7_LOCK = Lock()
_LOGGER = logging.getLogger(__name__)


class UUIDV7GuidAllocator:
    def next_guid(self) -> UUIDGUID:
        # uuid6 keeps process-wide monotonic state; serialize all SDK allocators.
        with _UUID7_LOCK:
            try:
                value = uuid6.uuid7()
            except OSError:
                _LOGGER.warning("UUIDv7 entropy failed; using Go-compatible UUIDv4 fallback", exc_info=True)
                value = uuid.uuid4()
        return UUIDGUID(value)

    def parse(self, raw: str) -> UUIDGUID:
        return UUIDGUID.parse(raw)
