# Manhattan Heist Dispatch

`heist.manhattan.ManhattanClient` submits an existing Heist task through the
official HTTP endpoint `POST /api/manhattan/heist/sdk/dispatch`. Pass the server
root, such as `http://shadow.example:5082`, to the client. Processor selection is
performed by the server; the Python SDK does not maintain a processor pool.

## Public API

```python
from heist.manhattan import (
    HeistDispatchRejectedError,
    HeistDispatchRequest,
    HeistDispatchResult,
    ManhattanClient,
    UrllibJsonTransport,
)


async def dispatch_calendar(task_guid: str) -> HeistDispatchResult:
    client = ManhattanClient(
        "http://shadow.example:5082",
        transport=UrllibJsonTransport(timeout_seconds=15),
    )
    return await client.dispatch(HeistDispatchRequest(
        heist_task_guid=task_guid,
        processor_identifier="calendar-processor",
    ))
```

The endpoint must support the dispatch SDK contract. Creating the client or
request does not make a network request. `dispatch()` makes one HTTP POST and
returns a frozen `HeistDispatchResult`.

## Processor Selection

| Request fields | Meaning |
| --- | --- |
| `processor_identifier="required-node"` | Strong designation. The server must use this processor or reject the request. |
| `affinity_processor="preferred-node"`, no designation | Prefer this processor when it is eligible; otherwise let the server select another eligible processor. |
| Both fields absent, `None`, empty, or whitespace | Automatic server selection. The POST body contains only `heistTaskGuid`. |
| Both fields nonempty | Strong designation takes precedence over affinity. The SDK forwards both fields; the server enforces the precedence. |

`heist_task_guid` is required. All three request fields require strings, are
trimmed, and allow at most 128 characters after trimming. Embedded ASCII
control characters are rejected. Empty optional processor values normalize to
`None` and are omitted from the JSON body.

The wire field names are `heistTaskGuid`, `processorIdentifier`, and
`affinityProcessor`. These choices apply to this submission. The SDK does not
write a task's persistent routing configuration, infer a default from its
caller, or retry a rejected designation using affinity or automatic selection.

## Results And Failures

`HeistDispatchResult` contains:

| Python attribute | Type |
| --- | --- |
| `accepted` | `bool` |
| `message` | `str`, empty when omitted |
| `processor_identifier` | `str \| None` |
| `client_id` | `int \| None` |
| `process_id` | `str \| None` |
| `heist_name`, `image_address` | `str \| None` |
| `instance_guid`, `ins_root_guid` | `str \| None` |

An accepted result confirms that dispatch was accepted, not that the business
task finished successfully. Optional identifiers depend on the server response.
The parser rejects missing/non-boolean `accepted` and incorrectly typed result
fields instead of coercing them into a successful result.

Handle these outcomes separately:

- `result.accepted is False`: the server returned an explicit dispatch rejection.
  Inspect `result.message`.
- `HeistDispatchRejectedError`: the server returned an explicit failed response
  envelope (`success=false` or a non-success `code`). The exception preserves
  the server's message.
- Transport failure, timeout, or malformed response: the outcome is uncertain.
  A request might have reached the server before its response was lost. The
  default transport reports HTTP/network failures as `RuntimeError`; injected
  transports may expose their own exception types. Check instance state before
  deciding whether to submit again.

The SDK does not retry any of these outcomes automatically. It also does not
provide a request idempotency key; repeated calls are separate submissions.
Applications that need replay protection must own that submission lifecycle.

## Instance Correlation

Manhattan is the authority for Heist execution state. Use a returned
`instance_guid` with `GET /api/manhattan/heist/sdk/instances/{instanceGuid}`.
If no instance GUID was returned, query
`GET /api/manhattan/heist/sdk/instances?taskGuid=<heist_task_guid>&page=1&limit=20`
and inspect the task's executions. An empty or incomplete list alone does not
prove that a timed-out dispatch never started.

`process_id`, `client_id`, and `ins_root_guid` describe different runtime
identities; they are not interchangeable with `instance_guid`. The Python
client currently exposes no typed `get_instance()` or `list_instances()`
methods. Use the application's existing instance-query integration or the
documented HTTP endpoints, and preserve these identifiers for correlation.
