from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import pytest

from heist.manhattan.processor import ManhattanProcessor
from odin.proc.settings import ProcessorConfig


def test_construct_does_not_connect_or_create_logs(config_file, allocators) -> None:
    guids, numeric_ids = allocators
    with patch("grpc.aio.insecure_channel") as channel:
        processor = ManhattanProcessor.from_config_file(config_file, guid_allocator=guids, guid_allocator64=numeric_ids)
    channel.assert_not_called()
    assert processor.guid_allocator is guids
    assert processor.guid_allocator64 is numeric_ids
    assert processor.control_config.client_id == 61001
    assert UUID(processor.control_config.client_guid).version == 7
    assert processor.registration is None
    guids.next_guid.assert_called_once()
    numeric_ids.next_guid_i64.assert_called_once()


def test_json5_unquoted_keys_comments_and_trailing_commas(tmp_path, allocators) -> None:
    source = tmp_path / "config.json5"
    source.write_text("""{
        // Real JSON5, not JSON.
        System: {
            Odin: {
                GrpcControl: {host: 'odin.test', port: 5888, clientPath: '/test',},
                Legionary: {nodeName: 'python-test'},
            },
        },
    }""", encoding="utf-8")
    result = ProcessorConfig.from_file(source, guid_allocator=allocators[0], guid_allocator64=allocators[1])
    assert result.control.host == "odin.test"
    assert result.control.insecure is False
    assert result.control.keepalive_time_seconds == 3600


@pytest.mark.parametrize("client_id", [None, 0, -1, -20])
def test_go_style_auto_numeric_identity(document, tmp_path, allocators, client_id) -> None:
    document["System"]["Odin"]["GrpcControl"]["clientId"] = client_id
    result = ProcessorConfig.from_mapping(document, base_path=tmp_path, guid_allocator=allocators[0], guid_allocator64=allocators[1])
    assert result.control.client_id == 61001
    allocators[1].next_guid_i64.assert_called_once()


def test_explicit_identity_skips_allocators(document, tmp_path, allocators) -> None:
    control = document["System"]["Odin"]["GrpcControl"]
    control.update(clientId=42, clientGuid="019E62B9-62C0-7E08-A9A7-F2DF92900001")
    result = ProcessorConfig.from_mapping(document, base_path=tmp_path, guid_allocator=allocators[0], guid_allocator64=allocators[1])
    assert result.control.client_id == 42
    assert result.control.client_guid == control["clientGuid"].lower()
    allocators[0].next_guid.assert_not_called()
    allocators[1].next_guid_i64.assert_not_called()


@pytest.mark.parametrize("section,field,value", [
    ("GrpcControl", "host", ""), ("GrpcControl", "host", "http://localhost"),
    ("GrpcControl", "port", True), ("GrpcControl", "clientPath", ""),
    ("GrpcControl", "clientId", True), ("GrpcControl", "clientId", 2**63),
    ("GrpcControl", "clientGuid", "not-a-guid"), ("GrpcControl", "clientGuid", 5),
    ("GrpcControl", "clientGuid", "00000000-0000-0000-0000-000000000000"),
    ("GrpcControl", "enable", False), ("GrpcControl", "enableHeartbeat", False),
    ("GrpcControl", "insecure", "false"), ("GrpcControl", "autoReconnect", 1),
    ("GrpcControl", "heartbeatIntervalMillis", 0), ("GrpcControl", "heartbeatIntervalMillis", True),
    ("GrpcControl", "keepAliveTimeSec", float("inf")), ("GrpcControl", "handshakeTimeoutMillis", -1),
    ("GrpcControl", "reconnectMaxMillis", 1),
    ("Legionary", "nodeName", " "), ("Legionary", "enable", False),
    ("Legionary", "rejoinOnControlReady", False), ("Legionary", "joinTimeoutMillis", float("nan")),
    ("Praetor", "enable", True),
])
def test_invalid_settings_rejected(document, tmp_path, allocators, section, field, value) -> None:
    document["System"]["Odin"][section][field] = value
    with pytest.raises(ValueError):
        ProcessorConfig.from_mapping(document, base_path=tmp_path, guid_allocator=allocators[0], guid_allocator64=allocators[1])


def test_execution_and_missing_endpoint_rejected(document, tmp_path, allocators) -> None:
    for change in ("execution", "host", "port"):
        data = deepcopy(document)
        if change == "execution":
            data["System"]["Proc"]["execution"]["enable"] = True
        else:
            del data["System"]["Odin"]["GrpcControl"][change]
        with pytest.raises(ValueError):
            ProcessorConfig.from_mapping(data, base_path=tmp_path, guid_allocator=allocators[0], guid_allocator64=allocators[1])


@pytest.mark.parametrize("source", ["{", "[]", "{System: null}", "{System: {}, System: {}}"])
def test_invalid_json5_has_source_context(tmp_path, allocators, source) -> None:
    path = tmp_path / "broken.json5"
    path.write_text(source, encoding="utf-8")
    with pytest.raises(ValueError, match="broken.json5") as error:
        ProcessorConfig.from_file(path, guid_allocator=allocators[0], guid_allocator64=allocators[1])
    assert error.value.__cause__ is not None


def test_paths_relative_to_config_and_millisecond_conversion(document, tmp_path, allocators, monkeypatch) -> None:
    root = tmp_path / "setup"
    root.mkdir()
    (root / "ca.pem").write_bytes(b"CA")
    document["System"]["Odin"]["GrpcControl"].update(
        insecure=False, rootCertificatesFile="ca.pem", heartbeatIntervalMillis=250,
        handshakeTimeoutMillis=4000, keepAliveTimeSec=60,
    )
    document["System"]["Tracer"].update(infoPath="../logs/info.log", errorPath="../logs/error.log")
    monkeypatch.chdir(tmp_path.parent)
    result = ProcessorConfig.from_mapping(document, base_path=root, guid_allocator=allocators[0], guid_allocator64=allocators[1])
    assert result.control.root_certificates == b"CA"
    assert result.control.heartbeat_interval_seconds == 0.25
    assert result.control.handshake_timeout_seconds == 4
    assert result.control.keepalive_time_seconds == 60
    assert result.tracer.info_path == tmp_path / "logs" / "info.log"
    assert not result.tracer.info_path.exists()


def test_empty_tls_file_and_duplicate_log_paths_rejected(document, tmp_path, allocators) -> None:
    (tmp_path / "empty.pem").write_bytes(b"")
    document["System"]["Odin"]["GrpcControl"]["rootCertificatesFile"] = "empty.pem"
    with pytest.raises(ValueError, match="must not be empty"):
        ProcessorConfig.from_mapping(document, base_path=tmp_path, guid_allocator=allocators[0], guid_allocator64=allocators[1])
    del document["System"]["Odin"]["GrpcControl"]["rootCertificatesFile"]
    document["System"]["Tracer"].update(infoPath="same.log", errorPath="same.log")
    with pytest.raises(ValueError, match="must be different"):
        ProcessorConfig.from_mapping(document, base_path=tmp_path, guid_allocator=allocators[0], guid_allocator64=allocators[1])
