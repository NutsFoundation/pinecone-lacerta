from datetime import datetime, timezone
import json
import logging
import os
import re
import time
from uuid import uuid4

from pinecone.logging.context import clean_context, current_context


_credentials = re.compile(r"(?i)(\b(?:password|passwd|secret|access_token|refresh_token|api_key|token)\b[\s\"']*[:=][\s\"']*)([^\s,;\"'&]+)")
_bearer = re.compile(r"(?i)(\bBearer\s+)[A-Za-z0-9._~+/=-]+")
_url_password = re.compile(r"(https?://)[^/\s@]+@", re.IGNORECASE)


def redact(value: str) -> str:
    return _url_password.sub(r"\1[redacted]@", _bearer.sub(r"\1[redacted]", _credentials.sub(r"\1[redacted]", value)))


def bounded_text(value: str, limit: int) -> tuple[str, bool]:
    raw = redact(value).encode("utf-8", errors="replace")
    return raw[:limit].decode("utf-8", errors="ignore"), len(raw) > limit


def event_from_record(record: logging.LogRecord, defaults: dict | None = None) -> dict:
    timestamp = time.time_ns()
    message, truncated = bounded_text(record.getMessage(), 32768)
    event = {
        "schema_version": 1,
        "timestamp": datetime.fromtimestamp(timestamp // 1_000_000_000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{timestamp % 1_000_000_000:09d}Z",
        "timestamp_ns": str(timestamp), "log_id": uuid4().hex,
        "level": record.levelname, "logger": record.name, "message": message,
        "stream": getattr(record, "log_stream", "logger"), "os_pid": str(os.getpid()),
        **current_context(), **clean_context(getattr(record, "pinecone_context", {})), **(defaults or {}),
    }
    exception = getattr(record, "remote_exception", "")
    if record.exc_info:
        exception = logging.Formatter().formatException(record.exc_info)
    elif record.exc_text:
        exception = record.exc_text
    if exception:
        event["exception"], clipped = bounded_text(str(exception), 16384)
        truncated |= clipped
    if truncated or getattr(record, "log_truncated", False):
        event["truncated"] = True
    return event


class JsonFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps(event_from_record(record), ensure_ascii=False, separators=(",", ":"))
