import argparse
import json
import os
import sys
from pathlib import Path


sdk_root = Path(os.environ.get(
    "ETHER_DREQ_SDK_PYTHON",
    r"\\b-serverwolf\PaladinHive\MyFiles\CodeScript\Project\Hazelnut\Sauron\ethercyber-prime\d-req-sdk\python",
))
if (sdk_root / "dreq").is_dir():
    sys.path.insert(0, str(sdk_root))

from dreq import CallerIdentity, Client, Route


def main():
    parser = argparse.ArgumentParser(description="Run one real EtherCyber distributed HTTP request")
    parser.add_argument("--url", default=os.environ.get("ETHER_REQ_URL"), required=False)
    parser.add_argument("--master", default=os.environ.get("ETHER_MASTER_URL", "http://127.0.0.1:5182"))
    parser.add_argument("--agent-id", default=os.environ.get("ETHER_AGENT_ID", ""))
    args = parser.parse_args()
    if not args.url:
        parser.error("--url or ETHER_REQ_URL is required")

    client = Client(
        args.master,
        default_route=Route(agent_id=args.agent_id),
        identity=CallerIdentity(
            type="service",
            biz_identity="test-req",
            service_id="pinecone-lacerta",
            instance_id=f"test-req-{os.getpid()}",
            environment="test",
        ),
    )
    handle = client.submit("GET", args.url, headers={"X-EtherCyber-Test": "test-req"})
    response = handle.await_result()
    print(json.dumps({
        "requestId": response.request_id,
        "statusCode": response.status_code,
        "headers": response.headers,
        "bodyBytes": len(response.body),
        "detail": handle.status().raw,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
