"""Small OS-neutral facilities for business artifacts (no artifact-engine import).

Configuration is ordinary JSON. Platform differences belong to maintained
cross-platform libraries, never to copied crypt32/systemd implementations.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import subprocess
import time


def read_json(path):
    """Read an object without including its potentially secret contents in errors."""
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (OSError, UnicodeError, ValueError, TypeError):
        raise ValueError("Cannot read JSON runtime configuration") from None


def load_node_config():
    path = os.environ.get("SATELLITE_NODE_CONFIG")
    if not path:
        raise ValueError("SATELLITE_NODE_CONFIG must point to a node JSON configuration")
    node = read_json(path)
    if any("dpapi" in key.lower() or key in {"credential_path", "credential_name"} for key in node):
        raise ValueError("OS-bound credential configuration is not supported; migrate to worker_token")
    for key in ("worker_token", "processor_identifier"):
        if not isinstance(node.get(key), str) or not node[key].strip():
            raise ValueError("Node configuration requires " + key)
    return node


class HeldFileLock:
    """A held lock with both context-manager and explicit close lifetimes."""
    def __init__(self, path):
        from filelock import FileLock, Timeout

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = FileLock(str(path))
        try:
            self._lock.acquire(timeout=0)
        except Timeout:
            raise BlockingIOError("Another worker owns the runtime lock") from None

    def close(self):
        self._lock.release()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def acquire_lock(path):
    return HeldFileLock(path)


def terminate_tree(pid, *, timeout=10, expected_created=None):
    """Terminate a known process tree, escalating after a bounded grace period.

    Never kill a recycled PID when the caller supplies its creation timestamp.
    psutil supplies the Windows/POSIX implementation.
    """
    import psutil

    try:
        parent = psutil.Process(pid)
        if expected_created is not None and parent.create_time() != expected_created:
            return
        children = parent.children(recursive=True)
    except psutil.NoSuchProcess:
        return
    processes = list(reversed(children)) + [parent]
    for process in processes:
        try:
            process.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(processes, timeout=timeout)
    for process in alive:
        try:
            process.kill()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(alive, timeout=timeout)
    if alive:
        raise TimeoutError("Process tree did not exit after termination")


def watch_parent(owner_pid=None):
    """Exit this worker and its children if its original owner disappears."""
    import psutil

    parent = psutil.Process(owner_pid or os.getppid())
    created = parent.create_time()
    current = psutil.Process()
    current_created = current.create_time()

    def wait():
        while True:
            try:
                if parent.create_time() != created or not parent.is_running() or parent.status() == psutil.STATUS_ZOMBIE:
                    break
            except psutil.NoSuchProcess:
                break
            threading.Event().wait(0.5)
        terminate_tree(current.pid, expected_created=current_created)

    thread = threading.Thread(target=wait, daemon=True, name="controller-watchdog")
    thread.start()
    return thread


def run_bounded(command, *, input, timeout, max_rss_bytes):
    """Run a finite parser with a portable, sampled RSS cap (not an OS sandbox)."""
    import psutil

    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE,
                               creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    owner = psutil.Process(process.pid)
    created = owner.create_time()
    deadline = time.monotonic() + timeout
    pending = input
    try:
        while True:
            try:
                output, error = process.communicate(pending, timeout=0.05)
                return subprocess.CompletedProcess(command, process.returncode, output, error)
            except subprocess.TimeoutExpired:
                pending = None
            if time.monotonic() >= deadline:
                raise TimeoutError('Document parser exceeded its time budget')
            try:
                used = sum(p.memory_info().rss for p in [owner] + owner.children(recursive=True))
            except psutil.NoSuchProcess:
                continue
            if used > max_rss_bytes:
                raise MemoryError('Document parser exceeded its sampled memory budget')
    except BaseException:
        terminate_tree(process.pid, timeout=2, expected_created=created)
        process.communicate(timeout=5)
        raise
