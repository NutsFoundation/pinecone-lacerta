# Processor Reconnect Devil Test

An opt-in real integration test. Python owns a Shadow Server Java process, a
byte-transparent TCP disconnect gate, and one unchanged `ManhattanProcessor`.
It never dispatches tasks or substitutes a fake registration service.

## Prerequisites

- Build the complete Shadow Server runtime following its `pack/README.md`.
- Use the configured JDK 11 executable and a final `clean package` boot jar.
- Stop the existing Shadow Server yourself before running. The harness refuses
  occupied ports and never kills or reuses an unrelated server.
- The databases and other dependencies referenced by Shadow's real configuration
  must be reachable.
- The node named in `tests/processor/config.json5` must already exist centrally.
  Its cluster and queue policy are used only as a template. The harness creates
  a uniquely named, exclusive test processor through the normal console API.

## Run

From the `pinecone-lacerta` root, with the SDK installed in the interpreter:

```powershell
& '.venv/Scripts/python.exe' -m tests.processor.devil.main --shadow-root 'E:/MyFiles/CodeScript/Project/Hazelnut/Sauron/shadow-prime'
```

The default is ten rounds. `--java`, `--processor-config`, `--output-root`,
`--startup-timeout`, and `--reconnect-timeout` are explicit overrides.
This entry point is not collected or launched by ordinary pytest runs.

## Assertions

Each round closes both ends of the actual TCP connection and blocks new relays
until the SDK has cleared registration and the central processor is Offline.
Restoring the gate must recover automatically, without calling `start()` again.

- Client identity and the persisted processor GUID remain unchanged.
- Each recovery has a new session GUID, matching SDK registration evidence.
- The central processor returns to Running with exactly one active session.
- The real server receives at least two heartbeats for that client and session.
- A direct mapper-backed API confirms one processor record and no assigned tasks.
- `stop()` leaves the processor Offline, with no connections or background
  asyncio tasks; observation continues beyond the configured retry interval.

HTTP success codes alone are insufficient: business success and response shape
are checked. Central connection/processor APIs are authoritative for state.
Because their last-active field is currently null, a narrowly enabled server
gRPC debug logger supplies heartbeat arrival evidence, not guessed timestamps.

## Ownership And Evidence

Outputs go to `build/processor/devil/<timestamp>-<id>/`: `report.json`,
`processor.json5`, Python logs, and Shadow logs. Temporary Shadow configuration
disables task scheduling/formation while retaining the real gRPC and data
access paths. Original configuration and existing processor records are not
modified. Temporary configuration copies are removed on exit.

Cleanup deletes only the created processor GUID, after checking its identity
and absence of tasks. It stops the owned Java process after SDK shutdown;
on Windows this uses process termination, not proof of graceful JVM shutdown.
Cleanup errors also fail the run. Logs may contain operational metadata and
must not be published without review.

Any failed round remains failed, with a nonzero exit and the failing stage in
the report. A new run has separate evidence; there is no automatic retry-until-
green behavior. This test does not cover silent network blackholes, server
restarts, artifact execution, or long-duration soak testing.

## Verified Run

On 2026-10-02, run `20261002-041703-22475136` passed 10/10 against the packaged
Shadow Server using Python 3.10.6. Recovery took 0.453-4.937 seconds. Each round
had one proxy connection and ten asyncio tasks; final owned pending tasks were
zero. The fixture was deleted and the Java process exited.

The increasing recovery interval reflects the current SDK's bounded backoff,
which does not reset after a healthy session. No production SDK changes were
needed for this baseline.

An additional full-suite run reported 171 passed and four failures in the
separate artifact subprocess tests (Windows `AssignProcessToJobObject` access
denied and pipe disconnect errors). Those failures are not counted as a passing
full regression and were not changed as part of this registration-only task.
