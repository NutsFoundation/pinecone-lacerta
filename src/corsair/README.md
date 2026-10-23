# Corsair SQL SDK

Install `pinecone-lacerta[corsair]`. This package has no Heist, Odin, Uruk or Zeus dependency.

```python
from corsair import CorsairClient, CorsairConfig

async with CorsairClient(CorsairConfig(endpoint_root, token)) as client:
    database = client.database(connection_name, database_name)
    result = await database.query("SELECT ? AS value", [123])
    print(result.first_row)
```

SQL uses `?` placeholders. `batch_execute(sql, rows)` is one gateway transaction
for one SQL statement; it never silently chunks or retries a request. Writes to
two different tables in two requests are not an atomic transaction. Query
pagination belongs to parameterized repository SQL, not a fabricated gateway API.

`CorsairError` exposes `error_code`, `http_status`, `recoverable`, `request_id` and
`outcome_unknown`. A recoverable error is not permission to repeat a write.
Cancellation, timeout or a broken response does not prove that SQL was rolled back.
Request IDs are tracing identifiers, not server-side idempotency keys.

Decimal and integers outside JSON's exact float64 range are sent as strings.
Dates/times are encoded explicitly; normalize timezone-aware values before binding.
Gateway query values are preserved as returned (typically strings or null).
Tokens are excluded from config repr; no SQL or parameters are logged by the SDK.

Run unit tests with `python -m pytest tests/corsair/unit -q`. Live read-only tests
require `CORSAIR_ENDPOINT`, `CORSAIR_TOKEN`, `CORSAIR_CONNECTION`, and
`CORSAIR_DATABASE`; they call the SDK rather than implementing gateway behavior.
