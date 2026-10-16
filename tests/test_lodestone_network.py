from pinecone.hydra.lodestone.service.arch import (
    NetworkEndpoint,
    NetworkMetadata,
    NetworkPort,
    merge_runtime_node_metadata,
)


def test_network_metadata_uses_redqueen_contract() -> None:
    value = NetworkMetadata(
        lan_ips=("192.168.1.173",),
        public_ports=(NetworkPort(protocol="HTTP", role="ManagementConsole", port=6781),),
        endpoints=(NetworkEndpoint.create(
            protocol="HTTP",
            host="192.168.1.173",
            port=6781,
            role="ManagementConsole",
            path="/",
        ),),
    ).to_metadata()
    assert value["version"] == 1
    assert value["lanIps"] == ["192.168.1.173"]
    assert value["publicPorts"] == [{"protocol": "HTTP", "port": 6781, "role": "ManagementConsole"}]
    assert value["endpoints"][0]["role"] == "ManagementConsole"


def test_network_metadata_is_explicitly_merged() -> None:
    value = merge_runtime_node_metadata(
        {"role": "edge"}, NetworkMetadata(lan_ips=("192.168.1.173",))
    )
    assert value["role"] == "edge"
    assert value["network"]["lanIps"] == ["192.168.1.173"]
