import json
import os
import urllib.parse
import urllib.request

import pytest

from dreq import CallerIdentity, Client, Route, Status


def _required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        pytest.skip(f"set {name} to run the real EtherCyber chain")
    return value


def _master_url():
    return os.environ.get("ETHER_MASTER_URL", "http://127.0.0.1:5182").rstrip("/")


def _client():
    route = Route(agent_id=os.environ.get("ETHER_AGENT_ID", "").strip())
    identity = CallerIdentity(
        type="service",
        biz_identity="test-req",
        service_id="pinecone-lacerta",
        instance_id=f"test-req-{os.getpid()}",
        environment="test",
    )
    return Client(
        _master_url(),
        request_timeout=float(os.environ.get("ETHER_REQ_TIMEOUT", "30")),
        poll_interval=0.2,
        default_route=route,
        identity=identity,
    )


def test_req_round_trip_through_master_and_edge():
    url = _required("ETHER_REQ_URL")
    client = _client()
    handle = client.submit(
        "GET",
        url,
        headers={"X-EtherCyber-Test": "test-req"},
    )
    response = handle.await_result()
    detail = handle.status()

    assert detail.status is Status.SUCCEEDED
    assert 200 <= response.status_code < 500
    assert response.request_id == handle.request_id
    assert response.body
    assert detail.raw.get("transport") == "grpc-data"
    assert int(detail.raw.get("receivedBytes", -1)) == len(response.body)
    assert int(detail.raw.get("dataFrames", 0)) >= 3


def test_req_is_visible_in_paginated_product_api():
    url = _required("ETHER_REQ_URL")
    client = _client()
    handle = client.submit("GET", url)
    handle.await_result()

    query = urllib.parse.urlencode({"page": 1, "pageSize": 20})
    request = urllib.request.Request(f"{_master_url()}/api/ethercyber/requests?{query}")
    with urllib.request.urlopen(request, timeout=10) as response:
        payload = json.loads(response.read().decode("utf-8"))

    assert payload["success"] is True
    page = payload["data"]
    assert isinstance(page["records"], list)
    assert page["page"] == 1
    assert page["pageSize"] == 20
    assert page["total"] >= len(page["records"])
    assert any(item.get("requestId") == handle.request_id for item in page["records"])
