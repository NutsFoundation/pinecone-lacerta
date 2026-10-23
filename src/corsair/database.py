from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from corsair.models import CorsairResult

if TYPE_CHECKING:
    from corsair.client import CorsairClient


class CorsairDatabase:
    def __init__(self, client: "CorsairClient", connection: str, database: str) -> None:
        if not connection.strip() or not database.strip():
            raise ValueError("Corsair connection and database are required")
        self.client = client
        self.connection = connection.strip()
        self.name = database.strip()

    async def query(self, sql: str, params: Sequence[Any] = ()) -> CorsairResult:
        return await self.client.request(self.connection, self.name, sql, "Query", [params])

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> CorsairResult:
        return await self.client.request(self.connection, self.name, sql, "Execute", [params])

    async def batch_execute(self, sql: str, rows: Sequence[Sequence[Any]]) -> CorsairResult:
        """One server transaction; never splits a batch or retries a write."""
        return await self.client.request(self.connection, self.name, sql, "BatchExecute", rows)
