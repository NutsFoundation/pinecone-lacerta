# pinecone-lacerta
Pinecone for Python

For typed task dispatch through the official HTTP SDK, see
[Manhattan Heist Dispatch](docs/manhattan-dispatch.md).

## Odin Processor Registration

Install the optional transport dependencies with `pip install -e ".[odin]"`.
The existing `heist.manhattan.client.ManhattanClient` remains the HTTP client
for Resident Heist metadata. Processor registration is a separate gRPC API:

```python
import asyncio

from heist.manhattan.processor import ManhattanProcessor
from odin.proc.config import GrpcControlConfig
from pinecone.util.guid import GuidAllocator


async def register_processor(
    node_name: str,
    control_config: GrpcControlConfig,
    guid_allocator: GuidAllocator,
    shutdown: asyncio.Event,
) -> None:
    processor = ManhattanProcessor(
        node_name, control_config, guid_allocator=guid_allocator,
    )
    await processor.serve(shutdown=shutdown)
```

The host can supply `GrpcControlConfig(host, port, client_id, client_guid,
client_path, ...)`, or use `ManhattanProcessor.from_config_file(path)`.
The SDK never guesses a configuration file or endpoint. TLS is the default;
plaintext must explicitly set `insecure=True`. CA certificates and optional
client certificate/key bytes are supported.

`client_id` is the positive int64 Odin RPC control identity, independent of
the processor GUID, service GUID, Hydra process PID, and OS PID. The host
must allocate a unique control identity per concurrent processor. Reconnects
retain that identity. The optional `guid_allocator` accepts the host's shared
allocator; the standalone default uses UUIDv7 on every supported Python version.

### Central Admission

- Pre-create an Incorporated processor in `odin_task_processor`, with the
  matching name and `is_local=false`. For the artifact-only registration test,
  configure `exec_caps=["PY_ARTIFACT"]` and `exclusive=true` centrally, and
  ensure no tasks designate this processor. Exclusive prevents ordinary
  load balancing, not explicit task assignments.
- The SDK sends those two capabilities, runtime `python`, and business path
  `/infra/odin/heist/manhattan` using the existing registration metadata.
- Central database capabilities remain authoritative. When a declaration
  is supplied, central admission rejects configured capabilities outside it.
  Registration neither creates the database row nor widens its capabilities.
- Manhattan accepts Python Artifact processors into its existing registry;
  the current JAR dispatch path still requires `NATIVE_JAR`.

### Lifecycle And Scope

`start()` waits for `CLIENT_READY`, then successful `JoinRegiment`. A single
supervised loop owns heartbeats and reconnects; each new stream re-registers.
Transient registration failures retry with bounded backoff. `[!Apoptosis]`,
control APOPTOSIS, protocol errors, and non-transient gRPC errors stop the loop.
Use `registration` for the current acknowledgement (`None` while disconnected),
`last_error` for diagnostics, and `wait_registered()` to await recovery or
receive a terminal failure. Background failures are also logged. `stop()` and
the async context manager close the channel and cancel owned tasks.
`serve()` also observes terminal background failures, supports a shutdown event,
and always cleans up. `wait_stopped()` observes termination without owning it.
Concurrent `stop()` calls share one cleanup operation.

The standalone configuration remains **registration only**. Without explicitly
injected images, execution commands return correlated `UNSUPPORTED_COMMAND`
errors. The opt-in Python wheel image kernel is documented in
[Artifact Runtime](docs/artifact-runtime.md); `SCRIPT` execution is not installed.
Do not widen central scheduling or remove node isolation just because an image
is installed. No Praetor, service registration, database migration, central
dispatch policy change, or automatic central processor creation is included.

### Standalone Host

The generic `odin.proc.processor.Processor` owns identities, allocators,
registration, and cleanup. `ManhattanProcessor` specializes only its business
path. Neither construction nor importing the SDK starts network activity.

```text
python -m heist.manhattan.processor --config /path/to/config.json5
python -m heist.manhattan.processor --config /path/to/config.json5 --duration 30
```

`--startup-timeout` defaults to 30 seconds. `--duration` is optional and starts
after successful registration; it provides a bounded smoke test. Ctrl+C,
SIGTERM, and Windows Ctrl+Break request cleanup, including during connection
startup. Signal handlers are restored. Fatal errors exit nonzero.

The explicit development runner is `python -m tests.processor.main`; it only
calls the SDK and selects `tests/processor/config.json5`. This fixture targets
the local development Odin endpoint and `b-ser-lizard-king-trident`. Ordinary
pytest runs never invoke this entry point or contact that endpoint.

Configuration uses JSON5, including comments, trailing commas, and unquoted
keys. Duplicate keys are rejected. Its Gladiator-style sections are:

- `System.Odin.GrpcControl`: required `host`, `port`, `clientPath`; optional
  `clientId`, `clientGuid`, `insecure`, `autoReconnect`, `keepAliveTimeSec`,
  `keepAliveTimeoutSec`, `heartbeatIntervalMillis`, `handshakeTimeoutMillis`,
  `reconnectInitialMillis`, and `reconnectMaxMillis`.
- `System.Odin.Legionary`: required `nodeName`; optional `joinTimeoutMillis`.
  `enable`, `enableHeartbeat`, and `rejoinOnControlReady` default to true in
  their respective sections; explicitly disabling them is rejected by this
  registration host instead of silently starting a partial system.
- `System.Odin.Praetor.enable` and `System.Proc.execution.enable` must be false
  or absent. Configuration-driven execution is not installed; use explicit SDK
  image composition for the artifact kernel.
- `System.Tracer`: `consoleTrace`, optional `infoPath` and `errorPath`.
  File handlers use UTF-8, open only on startup, and close on stop or failure.
  Injecting a logger leaves logging under the host's ownership.

TLS files use `rootCertificatesFile`, `privateKeyFile`, and `certificateChainFile`
in `GrpcControl`. Certificate and log paths resolve relative to the config file,
not the shell's current directory. This SDK does not boot Gladiator's Runtime,
Red, GladiusShell, or Rattlesnake subsystems.

HTTP/2 keepalive defaults to 3600 seconds, following the conservative Gladiator
setup. It is independent of the Odin application heartbeat (5000 milliseconds
by default). Aggressive HTTP/2 pings can trigger the server's `too_many_pings`
GOAWAY policy even when application heartbeats are healthy.

Absent/null/nonpositive `clientId` is allocated once with the shared i64
allocator. Absent/null/empty `clientGuid` is allocated once with the shared i128
allocator. An explicitly supplied GUID must be valid and nonzero. The central
processor GUID comes from `JoinRegiment`; it is not either client identity.
Both allocators can be injected into `from_config_file()` by an existing host.
Reconnects and explicit stop/start on the same object reuse those identities.
`run_forever()` owns a main-thread event loop; embedded services use `serve()`
or `start()/stop()` instead.

### Development

Install `pip install -e ".[odin,artifact,dev]"`, then run `python -m pytest`.
Tests start a loopback gRPC peer on an ephemeral port and do not contact
development servers or databases.

Regenerate protocol bindings from the authoritative Odin checkout:

```text
python tools/generate_odin_protocol.py <odin-runtime-grpc-control/proto>
```

The generator writes package-qualified imports directly; generated files
must not be manually edited. `grpcio-tools` is a development-only dependency.
Bindings live in `odin.protocol.generated`, not a package named `grpc`, so
an IDE-added protocol source root cannot shadow the third-party gRPC runtime.
For IDE runs, mark only `src` as the source root and use `.venv` as the
interpreter; do not mark build output or another environment's `site-packages`
as source roots.
The shared JetBrains `Processor` run configuration in `.run/Processor.run.xml`
uses the project's Windows `.venv` interpreter and sets `PYTHONPATH` to `src`
only. Automatic content/source-root injection is disabled, preventing other
verification environments from supplying incompatible native extensions.

## Lightweight Heist Schemes

The official `ManhattanClient` manages existing central scheme documents and
task bindings. `PythonArtifactImage(runtime, manhattan=client)` resolves a
task's binding at process start and passes a validated `context.scheme`
snapshot into the artifact, including subprocess workers. Bound schemes with
unsupported configuration or enabled hooks fail before artifact execution.
See [Lightweight Heist Schemes](docs/lightweight-schemes.md) for the supported
HTTP configuration, proxy modes, bounded retries and management API.

## GUID Allocators

`pinecone.util.guid` provides immutable `UUIDGUID` / `GUID64` values and
thread-safe `UUIDV7GuidAllocator` / `DefaultGuid64Allocator` implementations.
`GuidAllocator`, `GuidAllocator64`, and `WorkerIdAssigner` are structural
protocols, so hosts can supply their own implementations without inheritance.

```python
from pinecone.util.guid import DefaultGuid64Allocator, UUIDV7GuidAllocator


def allocate_control_identity(
    guids: UUIDV7GuidAllocator,
    numeric_ids: DefaultGuid64Allocator,
) -> tuple[int, str]:
    return numeric_ids.next_guid_i64(), str(guids.next_guid())
```

Allocate control identity once per processor lifetime and reuse it on reconnect.
Pass the same `guid_allocator` to `ManhattanClient` and `ManhattanProcessor`
to generate HTTP event IDs and gRPC frame IDs from the host's allocator.
The old callable `guid_factory` argument is removed, without a compatibility alias.
This utility does not install a Processor host or register a node automatically.

### Go Compatibility

- i128 uses UUIDv7 (`uuid6`, pure Python, supports Python 3.10), canonical UUID
  text, raw big-endian bytes, and **full 16-byte reversal** for little-endian.
  Its unsigned hash is FNV-1a-64; `int(guid)` is the signed int64 cast of that
  hash, not a lossless conversion and not a numeric control-ID allocator.
- i64 allocation defaults to **28/22/13**, with epoch **2026-07-01 UTC**.
  `GUID64` text and decoding deliberately retain Go's **29/21/13** layout.
  Therefore use `allocator.explain(value)` for the configured allocation
  layout; value-object fields are not the allocator's original fields.
- `bytes(UUIDGUID)` defaults to big-endian; `bytes(GUID64)` defaults to
  little-endian. `explain()` emits string-valued JSON with a local-time timestamp.
- Go's entropy-error behavior is preserved with warning logs: UUIDv7 falls
  back to UUIDv4 (a second failure propagates); random worker assignment returns
  zero. Invalid epoch strings retain the default epoch with a warning.
- The default worker assigner chooses a random ID in `[0, 1000)` in the normal
  case. It is **not a machine identity or distributed uniqueness guarantee**.
  Concurrent processes/allocators require distinct worker IDs from a host-owned
  `WorkerIdAssigner`. Go's signed MinInt64 random edge and pre-epoch arithmetic
  are retained; do not rely on those edge cases for positive control IDs.
- Allocation is serialized within one allocator. Clock rollback raises
  `RuntimeError`; timestamp exhaustion raises `OverflowError`; sequence
  exhaustion waits for the next second while yielding the thread. These are
  synchronous APIs, not async scheduling or persistence infrastructure.

Java layouts, Java hashing, worker registration, and machine-ID UUID variants
are outside this migration. No Java or Go production code is changed.

`tests/util/guid/go_vectors.json` contains values obtained from the current
Go implementation. Normal Python tests do not require Go. To verify the
fixture against a Go checkout, run from `pinecone-lupus/pinecone`:

```text
go run <lacerta>/tests/util/guid/reference.go <lacerta>/tests/util/guid/go_vectors.json
```

Omit the final argument to print fresh reference vectors. Values generated
from new entropy need not be identical across languages; representation,
hashing, finite-width arithmetic, and allocation layout are the shared contract.
