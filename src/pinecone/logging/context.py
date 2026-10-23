from contextlib import contextmanager
from contextvars import ContextVar
import logging


FIELDS = frozenset({
    "shadow_task_guid", "instance_guid", "ins_root_guid", "instance_name", "execution_guid",
    "remote_process_pid", "edge_guid", "processor_identifier", "runtime_guid", "os_pid",
})
_context: ContextVar[dict] = ContextVar("pinecone_log_context", default={})


def clean_context(values: dict | None) -> dict:
    return {key: str(value)[:512] for key, value in (values or {}).items()
            if key in FIELDS and value is not None and str(value)}


def current_context() -> dict:
    return dict(_context.get())


@contextmanager
def bind_context(**values):
    token = _context.set({**_context.get(), **clean_context(values)})
    try:
        yield
    finally:
        _context.reset(token)


class ContextLogger(logging.LoggerAdapter):
    def process(self, msg, kwargs):
        extra = dict(kwargs.get("extra") or {})
        extra["pinecone_context"] = {**clean_context(extra.get("pinecone_context")), **self.extra}
        kwargs["extra"] = extra
        return msg, kwargs


def context_logger(logger, **values):
    if isinstance(logger, ContextLogger):
        values = {**logger.extra, **values}
        logger = logger.logger
    return ContextLogger(logger, clean_context(values))
