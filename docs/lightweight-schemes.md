# Lightweight Heist Schemes

Manhattan remains the owner of scheme documents and task bindings. Install
`pinecone-lacerta[scheme]` for JSON5 parsing and the HTTP client; the `artifact`
extra includes these dependencies as well. Importing `heist.scheme` alone does
not import the HTTP client or JSON5 parser.

`ManhattanClient` provides async `list_schemes`, `get_scheme`, `create_scheme`,
`update_scheme`, `scheme_references`, `get_task_info`, `bind_task_scheme` and
`get_task_scheme`. Management uses the existing `/api/v2/heist/scheme` and
`/api/v2/heist/task` routes. `get_task_scheme` uses the official
`/api/manhattan/heist/sdk/tasks/{taskGuid}/scheme` endpoint and returns
`HeistTaskScheme`. Missing objects raise `LookupError`; malformed identities
and binding payloads fail explicitly.

Create allocates a GUID and reads the created document back. Binding validates
the target scheme and saves its actual version using a sparse task update.
An empty scheme GUID unbinds; `None` is not an unbind operation. The existing
central version snapshot does not freeze content or provide optimistic locking.

## Execution

Configure `PythonArtifactImage(runtime, manhattan=client)`. When a process has a
`heistTaskGuid`, starting it reads the binding, fetches the current document,
rejects enabled hooks and unsupported configuration, and creates a validated
`SchemeSnapshot`. An unbound task receives `context.scheme = None`. A missing
Manhattan client, failed lookup or invalid bound scheme produces `InitFailure`;
the artifact does not execute with a silently ignored binding.

Generic artifacts without a Heist task identifier remain supported. Direct
runtime callers can pass `scheme=SchemeSnapshot(...)` to `runtime.start`.
The snapshot travels through its own JSON worker protocol field and is
available in both execution modes. It is not inserted into business arguments,
logging context or environment variables.

```python
from heist.scheme import LightweightScheme, SchemeSnapshot

config = LightweightScheme.from_mapping({
    "HeistURL": "https://example.test/data",
    "RetrysHttpError": 2,
    "RetrysDelay": 250,
    "HttpBrowser": {
        "ConnectTimeout": 20000,
        "ReadTimeout": 20000,
        "ProxyStrategy": "NoProxy",
        "HeadConfigGroup": [{"AgentName": "source", "UserAgent": "Collector/1"}],
    },
})
snapshot = SchemeSnapshot("task-guid", "scheme-guid", config, version=1)
async with snapshot.http_client() as client:
    response = await client.get(config.heist_url, max_response_bytes=4 * 1024 * 1024)
```

## Supported Settings

Root settings are `HeistURL`, `RetrysHttpError`, `RetrysDelay`, and `HttpBrowser`.
HTTP settings are `HeadConfigGroup`, `Charset`, `ConnectTimeout`, `ReadTimeout`,
`FollowRedirects`, `EnableRandomDelay`, `RandomDelayMin`, `RandomDelayMax`,
`ProxyStrategy`, `SystemProxy`, and `ProxyGroup`. Durations in the stored document
are milliseconds. Defaults are 20-second connect/read timeouts, UTF-8, redirects
enabled, no retries, no delays and `NoProxy`.

Only one header group is supported. `UserAgent` becomes `User-Agent`, `AgentName`
is a label, and other valid custom header names are retained. Multiple groups,
conflicting header names and unsafe framing headers are rejected.

- `NoProxy` disables environment proxy lookup (`trust_env=False`).
- `SystemOnly` uses the execution process's environment proxy settings; the
  legacy `SystemProxy` object does not override them.
- `ProxyGroup` requires one HTTP proxy `{host, port}` and disables environment
  proxy lookup. Multiple proxies, authentication and SOCKS are unsupported.

The HTTP wrapper supports GET and HEAD. `RetrysHttpError` is the number of
additional attempts, limited to 0 through 10. Transport failures and HTTP
408/429/500/502/503/504 are retryable. Other status failures and oversized
responses fail immediately. `RetrysDelay` applies before retries; enabled
random delay applies before each request attempt. Timeout/delay fields are
bounded at 300000 ms. Response content is streamed with a decoded byte limit,
including compressed responses. Clients do not modify global environment or
the settings of separate Corsair/control-plane clients.

Unknown extension fields survive parsing and serialization. Known complex
execution fields, including children, orchestration, inheritance, templates,
legacy thread/range settings, and template expressions, are rejected. JSON5
duplicate keys and non-finite values are rejected; documents are limited to
256 KiB. These restrictions prevent the lightweight runtime from silently
ignoring settings that would change execution behavior.
