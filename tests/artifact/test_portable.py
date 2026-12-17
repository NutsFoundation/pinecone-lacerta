import json
import os
import subprocess
import sys

import pytest

from pinecone.runtime.portable import acquire_lock, load_node_config, read_json, terminate_tree


def test_node_config_plain_and_no_platform_branch(tmp_path, monkeypatch):
    path = tmp_path / "node.json"
    value = {"processor_identifier": "test-node", "worker_token": "test-secret", "satellite_url": "http://localhost"}
    path.write_text(json.dumps(value), encoding="utf-8-sig")
    monkeypatch.setenv("SATELLITE_NODE_CONFIG", str(path))
    assert load_node_config() == value
    path.write_text(json.dumps({**value, "credential_dpapi_path": "old"}))
    with pytest.raises(ValueError, match="OS-bound"):
        load_node_config()


def test_configuration_does_not_leak_contents(tmp_path, monkeypatch):
    path = tmp_path / "bad.json"
    path.write_text('{"secret": "sensitive-invalid')
    with pytest.raises(ValueError) as caught:
        read_json(path)
    assert "sensitive" not in str(caught.value)
    monkeypatch.delenv("SATELLITE_NODE_CONFIG", raising=False)
    with pytest.raises(ValueError, match="SATELLITE_NODE_CONFIG"):
        load_node_config()


def test_lock_contends_across_processes_then_releases(tmp_path):
    path = tmp_path / "worker.lock"
    script = "from pinecone.runtime.portable import acquire_lock; acquire_lock(__import__('sys').argv[1]).close()"
    with acquire_lock(path):
        result = subprocess.run([sys.executable, "-c", script, str(path)], capture_output=True)
        assert result.returncode != 0
    result = subprocess.run([sys.executable, "-c", script, str(path)], capture_output=True)
    assert result.returncode == 0, result.stderr


def test_terminate_tree_and_pid_reuse_guard():
    import psutil

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        created = psutil.Process(child.pid).create_time()
        terminate_tree(child.pid, timeout=1, expected_created=created + 1)
        assert child.poll() is None
        terminate_tree(child.pid, timeout=1, expected_created=created)
        child.wait(timeout=5)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
