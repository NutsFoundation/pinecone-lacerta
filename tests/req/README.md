# EtherCyber real request test

This directory calls the formal `d-req-sdk/python` package. It does not mock the Master, gRPC, Edge, or target HTTP server.

Required environment:

```text
ETHER_REQ_URL       Target URL reachable from the Edge Client
ETHER_MASTER_URL    Master HTTP root, default http://127.0.0.1:5182
ETHER_AGENT_ID      Optional exact Edge agent id
ETHER_DREQ_SDK_PYTHON Optional SDK path override
```

Run the real integration tests after Master and Edge are running:

```text
python -m pytest tests/req -q
```

Run one request and print the returned HTTP evidence:

```text
python tests/req/main.py --url http://target/echo
```
