import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import queue
import sys
import threading
import time

from pinecone.logging.format import JsonFormatter, event_from_record


class JsonLogRuntime(logging.Handler):
    """Explicit application-owned logging. Importing this module configures nothing."""

    def __init__(self, *, defaults: dict, path: Path | None, console: bool = False,
                 max_bytes: int = 16 * 1024 * 1024, backups: int = 8, capacity: int = 4096):
        if max_bytes < 65536 or backups < 1 or capacity < 1:
            raise ValueError("Invalid logging capacity or rotation settings")
        if path is None and not console:
            raise ValueError("At least one logging output is required")
        super().__init__(logging.INFO)
        self.defaults = dict(defaults)
        self.queue = queue.Queue(maxsize=capacity)
        self.dropped = 0
        self.write_errors = 0
        self._last_notice = 0.0
        self._closed_event = threading.Event()
        self._sinks = []
        self._previous = None
        if path is not None:
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            sink = RotatingFileHandler(path, maxBytes=max_bytes, backupCount=backups, encoding="utf-8")
            sink.handleError = lambda record: self._failed_write()
            self._sinks.append(sink)
        if console:
            sink = logging.StreamHandler(sys.stdout if path is None else sys.stderr)
            sink.handleError = lambda record: self._failed_write()
            self._sinks.append(sink)
        for sink in self._sinks:
            sink.setFormatter(logging.Formatter("%(message)s"))
        self._thread = threading.Thread(target=self._write, name="pinecone-log-writer", daemon=True)
        self._thread.start()

    def install(self):
        root = logging.getLogger()
        if self._previous is not None:
            return self
        self._previous = (list(root.handlers), root.level)
        root.handlers = [self]
        root.setLevel(logging.INFO)
        return self

    def emit(self, record):
        if not hasattr(self, "_closed_event") or self._closed_event.is_set():
            return
        try:
            event = event_from_record(record, self.defaults)
            self.queue.put_nowait(event)
        except queue.Full:
            self.dropped += 1
            self._notice()
        except Exception:
            self.write_errors += 1
            self._notice()

    def _failed_write(self):
        self.write_errors += 1
        self._notice()

    def _notice(self):
        now = time.monotonic()
        if now - self._last_notice < 5:
            return
        self._last_notice = now
        try:
            sys.__stderr__.write(f"Logging degraded: dropped={self.dropped} write_errors={self.write_errors}\n")
            sys.__stderr__.flush()
        except Exception:
            pass

    def _write(self):
        while not self._closed_event.is_set() or not self.queue.empty():
            try:
                event = self.queue.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                line = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
                record = logging.LogRecord("pinecone.output", logging.INFO, "", 0, line, (), None)
                for sink in self._sinks:
                    sink.handle(record)
            except Exception:
                self._failed_write()
            finally:
                self.queue.task_done()

    def flush_pending(self, timeout: float = 5) -> bool:
        deadline = time.monotonic() + timeout
        while self.queue.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.01)
        return not self.queue.unfinished_tasks

    def close(self):
        if not hasattr(self, "_closed_event") or self._closed_event.is_set():
            return
        if self._previous is not None:
            root = logging.getLogger()
            root.removeHandler(self)
            if not root.handlers:
                root.handlers, root.level = self._previous
            self._previous = None
        self._closed_event.set()
        if not hasattr(self, "_thread"):
            for sink in self._sinks:
                sink.close()
            super().close()
            return
        self._thread.join(timeout=5)
        if self._thread.is_alive():
            self._notice()
        else:
            for sink in self._sinks:
                sink.close()
        super().close()


def configure_worker_logging():
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
