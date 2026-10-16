import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from pinecone.util.guid import GuidAllocator64, UUIDGUID, UUIDV7GuidAllocator


@pytest.fixture
def document() -> dict:
    return {"System": {
        "Odin": {
            "GrpcControl": {"host": "127.0.0.1", "port": 5888, "clientPath": "/tests/processor", "insecure": True},
            "Legionary": {"nodeName": "python-test"},
            "Praetor": {"enable": False},
        },
        "Proc": {"execution": {"enable": False}},
        "Tracer": {"consoleTrace": False},
    }}


@pytest.fixture
def allocators() -> tuple[Mock, Mock]:
    guids = Mock(spec=UUIDV7GuidAllocator)
    guids.next_guid.return_value = UUIDGUID.parse("019e62b9-62c0-7e08-a9a7-f2df92900005")
    numeric_ids = Mock(spec=GuidAllocator64)
    numeric_ids.next_guid_i64.return_value = 61001
    return guids, numeric_ids


@pytest.fixture
def config_file(tmp_path: Path, document: dict) -> Path:
    path = tmp_path / "setup" / "config.json5"
    path.parent.mkdir()
    path.write_text("// JSON5 fixture\n" + json.dumps(document), encoding="utf-8")
    return path
