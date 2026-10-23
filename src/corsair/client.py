from collections.abc import Sequence
import json
from typing import Any

import httpx
from uuid6 import uuid7

from corsair.config import CorsairConfig
from corsair.database import CorsairDatabase
from corsair.errors import CorsairError
from corsair.models import CorsairResult, encode_parameter


class CorsairClient:
    def __init__(self, config: CorsairConfig, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.config = config
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(config.read_timeout_seconds, connect=config.connect_timeout_seconds),
            limits=httpx.Limits(max_connections=config.max_connections,
                               max_keepalive_connections=config.max_connections),
            transport=transport, follow_redirects=False, trust_env=False,
        )

    async def __aenter__(self) -> "CorsairClient":
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    def database(self, connection: str, database: str) -> CorsairDatabase:
        return CorsairDatabase(self, connection, database)

    async def request(
        self, connection: str, database: str, sql: str, mode: str,
        rows: Sequence[Sequence[Any]],
    ) -> CorsairResult:
        if not connection.strip() or not database.strip() or not sql.strip():
            raise ValueError("Corsair connection, database and SQL are required")
        if mode not in {"Query", "Execute", "BatchExecute"}:
            raise ValueError("Unsupported Corsair SQL mode")
        if isinstance(rows, (str, bytes)) or not isinstance(rows, Sequence):
            raise TypeError("Batch parameters must be a sequence of rows")
        if not rows or len(rows) > self.config.max_batch_size:
            raise ValueError("Corsair batch size is empty or exceeds the configured limit")
        if mode != "BatchExecute" and len(rows) != 1:
            raise ValueError("Query/Execute accept exactly one parameter row")
        params = []
        for row in rows:
            if isinstance(row, (str, bytes)) or not isinstance(row, Sequence):
                raise TypeError("SQL parameter row must be a sequence, not a string")
            params.append([encode_parameter(value) for value in row])
        if len({len(row) for row in params}) != 1:
            raise ValueError("SQL parameter rows must have equal lengths")
        request_id = str(uuid7())
        payload = json.dumps({
            "connection": connection, "databases": [database], "sql": sql,
            "mode": mode, "batchParams": params, "context": {"requestId": request_id},
        }, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        if len(payload) > self.config.max_request_bytes:
            raise ValueError("Corsair request exceeds the configured byte limit")
        status = None
        try:
            async with self._http.stream(
                "POST", self.config.endpoint_root + "/sql/v1/batch", content=payload,
                headers={"Content-Type": "application/json; charset=utf-8", "Accept": "application/json",
                         "X-Corsair-Token": self.config.token, "X-Request-Id": request_id},
            ) as response:
                status = response.status_code
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    content.extend(chunk)
                    if len(content) > self.config.max_response_bytes:
                        raise ValueError("Corsair response exceeds the configured byte limit")
            body = json.loads(content)
            if not isinstance(body, dict) or type(body.get("success")) is not bool:
                raise ValueError("Corsair response must contain boolean success")
            if not 200 <= status < 300 or body["success"] is not True:
                code = str(body.get("errorCode") or f"HTTP{status}")
                message = str(body.get("message") or "SQL gateway rejected request")
                raise CorsairError(
                    message.replace(self.config.token, "<redacted>"), error_code=code,
                    request_id=request_id, http_status=status,
                    recoverable=body.get("recoverable") is True,
                    outcome_unknown=mode != "Query" and (status >= 500 or body.get("recoverable") is True),
                )
            return CorsairResult.from_payload(body, request_id)
        except httpx.TransportError as exc:
            raise CorsairError(
                type(exc).__name__, error_code="TransportError", request_id=request_id,
                http_status=status, recoverable=True, outcome_unknown=mode != "Query",
            ) from None
        except (ValueError, UnicodeError) as exc:
            raise CorsairError(
                "Invalid or oversized gateway response", error_code="ProtocolError", request_id=request_id,
                http_status=status, outcome_unknown=mode != "Query",
            ) from None
