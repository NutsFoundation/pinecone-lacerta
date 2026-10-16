from dataclasses import replace
from unittest.mock import patch

import pytest

from odin.proc.config import GrpcControlConfig


def config() -> GrpcControlConfig:
    return GrpcControlConfig(
        host="odin.test", port=5086, client_id=12,
        client_guid="019e62b9-62c0-7e08-a9a7-f2df92900001", client_path="/tests/python",
    )


@pytest.mark.parametrize("changes", [
    {"host": ""}, {"host": "http://odin.test"}, {"port": 0}, {"port": True},
    {"client_id": 0}, {"client_id": 2**63}, {"client_id": True},
    {"client_guid": "not-a-guid"}, {"client_guid": "00000000-0000-0000-0000-000000000000"},
    {"client_path": ""}, {"heartbeat_interval_seconds": 0},
    {"insecure": "false"}, {"auto_reconnect": 1},
    {"handshake_timeout_seconds": float("inf")}, {"reconnect_max_seconds": 0.1},
    {"private_key": b"key"}, {"insecure": True, "root_certificates": b"cert"},
])
def test_invalid_config_fails_before_network_io(changes: dict) -> None:
    with pytest.raises(ValueError):
        replace(config(), **changes)


def test_tls_is_default_and_credentials_are_honored() -> None:
    with patch("grpc.ssl_channel_credentials") as credentials, patch("grpc.aio.secure_channel") as channel:
        value = replace(config(), root_certificates=b"root", private_key=b"key", certificate_chain=b"chain")
        value.open_channel()
        credentials.assert_called_once_with(b"root", b"key", b"chain")
        assert channel.call_args.args == ("odin.test:5086", credentials.return_value)


def test_explicit_insecure_and_ipv6_target() -> None:
    with patch("grpc.aio.insecure_channel") as channel:
        replace(config(), host="::1", insecure=True).open_channel()
        assert channel.call_args.args == ("[::1]:5086",)
