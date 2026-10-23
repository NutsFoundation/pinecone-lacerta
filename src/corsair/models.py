from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
import math
from typing import Any


@dataclass(frozen=True)
class CorsairResult:
    mode: str
    affected_rows: int
    columns: tuple[str, ...]
    rows: tuple[dict[str, Any], ...]
    row_count: int
    cost_millis: int
    request_id: str

    @property
    def first_row(self) -> dict[str, Any] | None:
        return self.rows[0] if self.rows else None

    @classmethod
    def from_payload(cls, body: dict, request_id: str) -> "CorsairResult":
        columns = body.get("columns", [])
        rows = body.get("rows", [])
        if not isinstance(columns, list) or any(not isinstance(c, str) for c in columns):
            raise ValueError("Invalid Corsair columns")
        if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
            raise ValueError("Invalid Corsair rows")
        counts = [body.get(k, 0) for k in ("affectedRows", "rowCount", "costMillis")]
        if any(type(n) is not int or n < 0 for n in counts):
            raise ValueError("Invalid Corsair result counters")
        if not isinstance(body.get("mode", ""), str):
            raise ValueError("Invalid Corsair result mode")
        return cls(body.get("mode", ""), counts[0], tuple(columns), tuple(rows),
                   counts[1], counts[2], request_id)


def encode_parameter(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, int):
        # The Go gateway decodes JSON numbers into float64 before binding SQL.
        return str(value) if abs(value) > 2**53 - 1 else value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite SQL decimal")
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Non-finite SQL float")
        return value
    if isinstance(value, (datetime, time)):
        if value.tzinfo is not None:
            raise ValueError("Normalize timezone-aware SQL values explicitly before binding")
        return value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"Unsupported SQL parameter type: {type(value).__name__}")
