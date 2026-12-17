# Python Artifact Kernel

## Boundaries

`heist.artifact` executes trusted pure Python wheels locally, without Odin or
gRPC. Install `pinecone-lacerta[artifact]`. `odin.proc.image` defines generic
image contracts and never imports Heist. The concrete `PythonArtifactImage`
lives in `heist.manhattan.processor.artifact_image` and is explicitly composed
into `ManhattanProcessor`.

This is an execution kernel, not a scheduler, package repository, dependency
resolver, malicious-code sandbox, or complete Heist business lifecycle.
Resident metadata reporting, Scheme synchronization, frontend changes, central
dispatch policies and Praetor task consumption are not implemented here.

## Wheel Contract

Build with the standard `python -m build --wheel` toolchain. Example metadata:

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "spot-collector"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = ["pinecone-lacerta>=0.1,<0.2"]

[project.entry-points."pinecone.artifacts"]
main = "spot_collector.entry:main"

[tool.setuptools.packages.find]
where = ["src"]
```

The entry must be `async def main(context)`. `None`/`0` means success; integer
codes 1..255 mean failure. Exceptions are captured as failure results. The
context supplies a stable execution GUID, JSON arguments, a logger, a
`stop_requested` asyncio event, and optional host-owned `services`.

```python
async def main(context):
    context.logger.info("collector started")
    try:
        await context.stop_requested.wait()
    finally:
        # Close resources created by this execution, not borrowed host services.
        pass
```

Only compatible `*-none-any.whl` / purelib wheels are admitted. Package data
inside Python packages is supported through `importlib.resources`. This first
version rejects wheel `.data` schemes, native libraries, `.pth` hooks, path
traversal, duplicate paths, symlinks, reserved SDK/stdlib module names, dependency
URLs and dependency extras. Base dependency markers, Requires-Python and
installed dependency versions are checked. Dependencies are never downloaded
or installed into the host by task execution.

Entry points must belong to the wheel. Different entries may share a wheel.
No business-module scanning, `eval`, or ad hoc class-name conventions are used.

## Local API

```python
from pathlib import Path
from heist.artifact import ArtifactRef, ArtifactRuntime, ExecutionMode, RuntimeConfig

async def execute(wheel_path: Path):
    async with ArtifactRuntime(RuntimeConfig(
        cache_root=Path("./system/artifact/cache"),
        work_root=Path("./system/artifact/work"),
    )) as runtime:
        artifact = await runtime.prepare(ArtifactRef.from_file(wheel_path))
        execution = await runtime.start(
            artifact, entry="main", mode=ExecutionMode.Subprocess,
            arguments={"symbol": "BTCUSDT"}, timeout_seconds=60,
        )
        return await execution.wait()
```

Hosts may inject `guid_allocator` and `logger` into `ArtifactRuntime`. The
allocator is the existing Pinecone GUID contract. Local execution GUIDs are
not fabricated Hydra PIDs. `ArtifactRef.from_file` hashes a trusted local
wheel; remote references must supply an independently trusted expected SHA-256:

```python
reference = ArtifactRef(source=artifact_url, sha256=expected_sha256)
```

`prepare` accepts a local filesystem path or an HTTP(S) URL ending in `.whl`.
Use HTTPS and a trusted artifact source in production. There is no fallback
URL, credential-bearing URL support, or automatic OSS/UOFS integration.

Preparation is bounded by size, file-count and download limits, uses a
cross-process lock, validates wheel RECORD, installs with PyPA installer into a
staging directory, and atomically publishes a SHA-256 cache directory. Reuse
rechecks the wheel hash and installed RECORD. The cache is host-owned trusted
storage, not a tamper-proof boundary against other local programs.

`start` returns a handle after admission, not after business initialization.
`wait_started` waits for the entry to be loaded and runnable, or raises if it
ended before starting. `wait` returns a frozen result and does not transfer
execution ownership to the waiter; cancelling a waiter does not stop the job.
Timeout includes time waiting for a concurrency slot. Omit it for a resident
execution. Runtime/handles belong to one asyncio event loop.

Results separate termination reason (`Completed`, `Failed`, `InitFailure`,
`Cancelled`, `TimedOut`, `Killed`) from the OS/entry exit code, timestamps and
error text. The execution state is Pending, Running, Stopping or Finished.

## InProcess

Use only for trusted, cooperative async entries with compatible host dependencies.
`services` is passed directly; its explicit interface is agreed between the
host and business entry. The runtime neither closes borrowed services nor
mutates host cwd, environment or root logging. stdout remains the host's stdout;
use the context logger to retain execution attribution.

Modules are checked for host-name collisions, then their digest and cache mount
are pinned for the interpreter lifetime. Lazy imports and resource reads keep
working after a run. A conflicting version/location is rejected, including
after the earlier run ended. This intentionally does not pretend that deleting
`sys.modules` unloads a Python application. Retain pinned cache directories until
host exit; new versions use a fresh worker or a restarted host.

`stop(grace_seconds=...)` first sets the stop event, then cancels the business
coroutine after one grace interval, then waits another grace interval. If the
entry suppresses cancellation, stop raises TimeoutError and the execution stays
owned in Stopping. `kill` is rejected. Blocking native code or infinite CPU
loops can block the host event loop and defeat cooperative deadlines; use
Subprocess for such work. InProcess is not crash isolation.

## Subprocess

Each execution starts a worker using `sys.executable -I -B -u` and an absolute
SDK bootstrap derived from the installed/editable package location. The worker
uses the same environment's dependencies. It does not inherit arbitrary
PYTHONPATH roots, user-site packages or business cwd as import roots. Startup
checks protocol version, Python version and SDK root. `services` is rejected.

Control uses length-bounded JSON frames on an authenticated loopback connection,
separate from stdout/stderr; no pickle. Loopback is private worker IPC, not an
Odin endpoint fallback. Business receives arguments through its context rather
than internal worker launch arguments. Other normal host environment variables
are inherited; do not run untrusted artifacts with privileged host credentials.

Each run retains `<work_root>/<execution_guid>/stdout.log` and `stderr.log`.
Files are capped while streams continue to drain. Workspace/log retention and
cache eviction are explicit host policies; no automatic deletion of pinned or
potentially in-use versions is attempted. Completed artifact executions are
automatically removed from the runtime's active map. `forget(guid)` is an
idempotent explicit release, not deletion of logs or imported modules.
`max_records` bounds unfinished execution objects, never lifetime execution count.

The process control adapter persists command hashes, request aliases and terminal
snapshots in a local SQLite WAL journal before releasing process handles and
monitors. Production hosts supply a stable `journal_path`; temporary SDK instances
use an isolated disk journal. Stored arguments/environment values are not copied
into the journal. Terminal queries and duplicate creates read the snapshot without
restarting business code. An unfinished identity recovered after host loss fails
with `PROCESS_STATE_UNCERTAIN`, requiring reconciliation before any retry.

Terminal replay reads at most 32 pending receipts per cycle, every 60 seconds.
The Manhattan collector confirms durable completion through the existing instance
API, matching instance GUID, remote PID, terminal state and exit code; transport
send success alone does not acknowledge a receipt. Confirmed compact identities
remain available for late deduplication. Historical journal deletion is not
automatic. New reservations stop if the local journal disk has less than 64 MiB
free. No per-heartbeat history scan or central database polling was added.

`stop` requests cooperation over IPC and escalates to process-tree termination;
`kill` forces termination directly. Windows uses a Job Object with
KILL_ON_JOB_CLOSE, attached to the authenticated actual worker PID before
business code loads (venv python.exe may be a redirector). POSIX workers use a
new session/process group. Group/job cleanup also runs on normal worker exit.
The worker watches parent IPC loss; Windows job ownership additionally handles
abrupt parent death. Child processes that deliberately escape OS containment
are outside this trusted-artifact contract. POSIX behavior requires platform
acceptance testing; Windows coverage is not evidence of POSIX validation.

## Odin Image Composition

Install `pinecone-lacerta[odin,artifact]` and explicitly supply the image:

```python
from heist.manhattan.processor import ManhattanProcessor
from heist.manhattan.processor.artifact_image import PythonArtifactImage

processor = ManhattanProcessor.from_config_file(
    processor_config,
    images=(PythonArtifactImage(runtime),),
)
await processor.serve(shutdown=shutdown_event)
```

The caller owns the ArtifactRuntime and closes it after the processor. Processor
stop reaps only its image executions; it does not close a shared host runtime.
The existing standalone JSON5 runner remains registration-only; keep
`System.Proc.execution.enable` and `System.Odin.Praetor.enable` false. Explicit
SDK injection is the only opt-in in this kernel release.

Image address is the wheel URI/path. Startup arguments follow Odin's existing
`--key=value` encoding:

```text
--artifact.sha256=<64 lowercase hex characters>
--artifact.entry=main
--artifact.arguments={"symbol":"BTCUSDT"}
--artifact.timeoutSeconds=60
```

Only sha256 is mandatory. Entry defaults to main, arguments to an empty object,
and omitted timeout permits indefinite execution. Unknown/duplicate keys,
environment and working-directory overrides are rejected. No remote switch can
select InProcess. The source URI suffix selects this installed image handler;
central execution-capability admission remains a separate existing safeguard.

CREATE prepares without running. START admits exactly one execution per retained
Hydra PID; repeated identical creation/start commands reuse it. VITALIZE combines
creation and start. QUERY is read-only. HAS/CONTAIN checks actual owned records.
SIGNAL supports SIGTERM/SIGINT/SIGKILL; stopping before START prevents execution.
Hydra PID, local execution GUID and OS PID remain distinct identities.

Commands are handled outside the control receive loop with bounded pending
commands. Termination maps back to existing Odin statuses and reasons, including
Expected, InitFailure, SignalApoptosis, SignalInterrupted and SignalElimination.
Only successful natural completion maps to Terminated; error/signal outcomes
use Error with their explicit termination reason, avoiding false Finished
classification in the current Manhattan dispatcher.

Stream disconnection cancels response waiters, not image executions. On reconnect,
the client resumes waiting for known executions and replays their terminal
reports; delivery is not claimed exactly-once. The existing central gRPC path
does not implement the complete process-snapshot recovery flow. No promise is
made that a central already-Lost process can be revived or that execution can
survive processor restart. Persisted queues, durable result outboxes, checkpoint
recovery and central reconciliation remain separate work.

The central Manhattan native-JAR dispatch guard is unchanged. These tests do
not enable actual business scheduling or demonstrate full Praetor integration.

## Verification

Install development dependencies with `pip install -e ".[artifact,odin,dev]"`.
`python -m pytest tests/artifact` builds real wheels with setuptools and tests
both execution modes, resources, failures, cancellation, timeouts, module version
conflicts, worker environment isolation, log caps, wheel integrity, local HTTP
fetching, Windows descendant reaping and a loopback gRPC Odin peer. It does not
contact development Odin or alter database rows.

Also run the complete existing suite and installed-wheel tests with
`python -m pytest -q -o pythonpath= --import-mode=importlib`. Keep verification
environments out of IDE source roots.
