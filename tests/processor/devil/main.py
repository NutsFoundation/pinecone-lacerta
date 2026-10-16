"""Run explicitly with: python -m tests.processor.devil.main --shadow-root PATH."""

import argparse
import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
import logging
from pathlib import Path
import sys
import traceback
from urllib.error import URLError
from uuid import uuid4

from heist.manhattan.processor import ManhattanProcessor

from .harness import ShadowHarness, read_config, write_json
from .probe import ShadowProbe, offline, online, require, wait_until
from .proxy import DisconnectProxy


class RegistrationEvidence(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.sessions: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.msg == "Processor %s registered in control session %s":
            self.sessions.append(record.args[1])


async def run(args, output: Path, report: dict) -> None:
    shadow = ShadowHarness(args.shadow_root, args.java, output)
    proxy = None
    processor = None
    probe = None
    guid = None
    logger = logging.getLogger("processor.devil")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    evidence = RegistrationEvidence()
    file_handler = logging.FileHandler(output / "processor.log", encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(file_handler)
    logger.addHandler(evidence)
    baseline_tasks = set(asyncio.all_tasks())
    node = "lacerta-devil-" + output.name
    report["node"] = node
    report["cleanup"] = {}

    def stage(value: str) -> None:
        report["stage"] = value
        write_json(output / "report.json", report)
        print(f"[ProcessorDevil] {value}", flush=True)

    def check() -> None:
        shadow.check()
        if proxy:
            require(not proxy.errors, f"Fault proxy failed: {proxy.errors}")

    try:
        stage("boot-preflight")
        await asyncio.to_thread(shadow.prepare)
        report["artifact"] = shadow.artifact
        report["timeouts"] = {"startup": args.startup_timeout, "offline": shadow.offline_timeout,
                              "reconnect": args.reconnect_timeout}
        shadow.start()
        report["serverPid"] = shadow.process.pid
        probe = ShadowProbe(f"http://127.0.0.1:{shadow.http_port}")
        stage("server-startup")

        async def ready():
            try:
                return await probe.processors(node)
            except (URLError, ConnectionError, TimeoutError, OSError):
                return None

        await wait_until("Shadow HTTP readiness", ready, lambda result: result is not None,
                         timeout=args.startup_timeout, check=check)
        stage("create-owned-fixture")
        config = read_config(args.processor_config)
        template = config["System"]["Odin"]["Legionary"]["nodeName"]
        guid = await probe.create_fixture(node, template)
        report["processorGuid"] = guid
        proxy = DisconnectProxy("127.0.0.1", shadow.grpc_port)
        await proxy.start()
        config["System"]["Odin"]["Legionary"]["nodeName"] = node
        control = config["System"]["Odin"]["GrpcControl"]
        control.update(host="127.0.0.1", port=proxy.port)
        control.pop("clientId", None)
        control.pop("clientGuid", None)
        config["System"]["Tracer"] = {"consoleTrace": False}
        path = output / "processor.json5"
        write_json(path, config)
        processor = ManhattanProcessor.from_config_file(path, logger=logger)
        client_id = processor.control_config.client_id
        identity = (client_id, processor.control_config.client_guid)
        report["identity"] = {"clientId": str(client_id), "clientGuid": identity[1]}
        report["proxyPort"] = proxy.port

        async def snapshot():
            state = await probe.snapshot(node, guid, client_id)
            state["sdkRegistration"] = asdict(processor.registration) if processor.registration else None
            return state

        async def await_online():
            return await wait_until("Processor online", snapshot,
                                    lambda value: online(value, client_id) and value["sdkRegistration"] is not None,
                                    timeout=args.reconnect_timeout, check=check)

        async def await_offline():
            return await wait_until("Processor offline", snapshot,
                                    lambda value: offline(value) and value["sdkRegistration"] is None,
                                    timeout=shadow.offline_timeout, check=check)

        async def heartbeat_evidence(session: str):
            start_count = shadow.heartbeat_count(client_id, session)
            async def count():
                state = await snapshot()
                require(online(state, client_id), f"Lost online state during heartbeat observation: {state}")
                require(state["connections"][0]["identity"] == session, "Session changed without injected fault")
                return shadow.heartbeat_count(client_id, session)
            return await wait_until("Two server-received heartbeats", count, lambda total: total >= start_count + 2,
                                    timeout=max(10, processor.control_config.heartbeat_interval_seconds * 4), check=check)

        stage("initial-registration")
        initial = await processor.start(timeout=args.reconnect_timeout)
        require(initial.guid == guid, f"JoinRegiment returned wrong processor: {initial}")
        state = await await_online()
        session = state["connections"][0]["identity"]
        require(evidence.sessions == [session], "SDK and server disagree about initial session")
        report["initial"] = {"state": state, "database": await probe.persisted(node, guid),
                             "heartbeats": await heartbeat_evidence(session)}
        seen = {session}
        for number in range(1, args.rounds + 1):
            stage(f"round-{number:02d}-disconnect")
            row = {"round": number, "oldSession": session, "status": "RUNNING"}
            report["rounds"].append(row)
            started = asyncio.get_running_loop().time()
            await proxy.disconnect()
            row["offline"] = await await_offline()
            row["offlineSeconds"] = round(asyncio.get_running_loop().time() - started, 3)
            require(proxy.active_connections == 0, "Proxy retained a disconnected relay")
            stage(f"round-{number:02d}-reconnect")
            started = asyncio.get_running_loop().time()
            proxy.restore()
            recovered = await processor.wait_registered(timeout=args.reconnect_timeout)
            require(recovered == initial, "Registration metadata drifted after reconnect")
            require((processor.control_config.client_id, processor.control_config.client_guid) == identity,
                    "SDK control identity drifted")
            row["online"] = await await_online()
            row["reconnectSeconds"] = round(asyncio.get_running_loop().time() - started, 3)
            session = row["online"]["connections"][0]["identity"]
            require(session not in seen, "Reused a stale server session")
            require(evidence.sessions[-1] == session and len(evidence.sessions) == number + 1,
                    f"SDK registration/session evidence mismatch: {evidence.sessions}")
            seen.add(session)
            row["newSession"] = session
            row["heartbeats"] = await heartbeat_evidence(session)
            row["database"] = await probe.persisted(node, guid)
            row["asyncioTasks"] = len(asyncio.all_tasks())
            row["proxyConnections"] = proxy.active_connections
            require(proxy.active_connections == 1, "Unexpected duplicate TCP connection")
            row["status"] = "PASS"
            print(f"[ProcessorDevil] {number}/{args.rounds} PASS offline={row['offlineSeconds']}s "
                  f"reconnect={row['reconnectSeconds']}s session={session}", flush=True)
            write_json(output / "report.json", report)

        stage("stop-no-resurrection")
        await asyncio.wait_for(processor.stop(), 10)
        report["stopped"] = await await_offline()
        accepted = proxy.accepted
        deadline = asyncio.get_running_loop().time() + processor.control_config.reconnect_max_seconds + 1
        while asyncio.get_running_loop().time() < deadline:
            check()
            require(processor.registration is None and offline(await snapshot()), "Processor resurrected after stop")
            require(proxy.accepted == accepted, "New connection after stop")
            await asyncio.sleep(0.25)
        await proxy.close()
        require(proxy.active_connections == 0, "Proxy leaked connections")
        remaining = [task for task in asyncio.all_tasks() - baseline_tasks if not task.done()]
        require(not remaining, f"Leaked asyncio tasks: {remaining}")
        report["cleanup"]["processorStopped"] = True
        report["cleanup"]["pendingAsyncioTasks"] = 0
    finally:
        cleanup_errors = []
        if processor:
            try:
                await asyncio.wait_for(processor.stop(), 10)
            except BaseException as exc:
                cleanup_errors.append(f"processor stop: {exc!r}")
        if proxy:
            try:
                await asyncio.wait_for(proxy.close(), 10)
                report["cleanup"]["proxyClosed"] = proxy.active_connections == 0
            except BaseException as exc:
                cleanup_errors.append(f"proxy close: {exc!r}")
        if guid and probe:
            try:
                shadow.check()
                await probe.delete_fixture(node, guid)
                report["cleanup"]["fixtureDeleted"] = True
            except BaseException as exc:
                cleanup_errors.append(f"fixture cleanup: {exc!r}")
        try:
            report["cleanup"]["server"] = await asyncio.to_thread(shadow.close)
        except BaseException as exc:
            cleanup_errors.append(f"server cleanup: {exc!r}")
        logger.removeHandler(evidence)
        logger.removeHandler(file_handler)
        file_handler.close()
        report["cleanup"]["errors"] = cleanup_errors
        if cleanup_errors and sys.exc_info()[0] is None:
            raise RuntimeError(f"Cleanup failed: {cleanup_errors}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shadow-root", required=True, type=Path)
    parser.add_argument("--java", type=Path, default=Path("D:/ProgramFiles/ToolChains/Java/jdk11x64/bin/java.exe"))
    parser.add_argument("--processor-config", type=Path, default=Path(__file__).parents[1] / "config.json5")
    parser.add_argument("--output-root", type=Path, default=Path("build/processor/devil"))
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--startup-timeout", type=float, default=180)
    parser.add_argument("--reconnect-timeout", type=float, default=30)
    args = parser.parse_args()
    if args.rounds < 1 or args.startup_timeout <= 0 or args.reconnect_timeout <= 0:
        parser.error("Round count and timeouts must be positive")
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8]
    output = (args.output_root / run_id).resolve()
    output.mkdir(parents=True)
    report = {"status": "RUNNING", "startedAt": datetime.now(timezone.utc).isoformat(),
              "rounds": [], "plannedRounds": args.rounds, "python": sys.version, "output": str(output)}
    print(f"[ProcessorDevil] artifacts={output}", flush=True)
    try:
        asyncio.run(run(args, output, report))
        report["status"] = "PASS"
    except BaseException as exc:
        report.update(status="FAIL", error=repr(exc), traceback=traceback.format_exc())
        print(report["traceback"], file=sys.stderr)
    finally:
        report["finishedAt"] = datetime.now(timezone.utc).isoformat()
        write_json(output / "report.json", report)
    passed = sum(item["status"] == "PASS" for item in report["rounds"])
    print(f"[ProcessorDevil] {report['status']} {passed}/{args.rounds}; report={output / 'report.json'}", flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
