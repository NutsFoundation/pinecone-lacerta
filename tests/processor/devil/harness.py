from collections import Counter
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import json5

from .probe import require


GRPC_LOGGER = "com.walnut.odin.proc.server.transport.grpc.GrpcRemoteProcessControlTransport"


def read_config(path: Path) -> dict:
    return json5.loads(path.read_text(encoding="utf-8"), allow_duplicate_keys=False)


def write_json(path: Path, document: object) -> None:
    path.write_text(json.dumps(document, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")


def inspect_boot_jar(jar: Path) -> dict:
    required = {
        "com/sauron/shadow/ShadowBoot.class",
        "com/walnut/odin/system/Odin.class",
        "com/walnut/odin/proc/server/transport/grpc/GrpcRemoteProcessControlTransport.class",
        "com/walnut/odin/proc/server/transport/grpc/GrpcProcessorLifecycleService.class",
        "com/sparta/odin/console/processor/TaskProcessorRuntimeController.class",
        "com/sparta/odin/console/rpc/TaskRpcController.class",
    }
    found = {}
    with ZipFile(jar) as boot:
        manifest = boot.read("META-INF/MANIFEST.MF").decode("utf-8")
        require("Start-Class: com.sauron.shadow.ShadowBoot" in manifest, "Not the Shadow boot artifact")
        for name in boot.namelist():
            if name.startswith("BOOT-INF/classes/") and name.removeprefix("BOOT-INF/classes/") in required:
                found[name.removeprefix("BOOT-INF/classes/")] = name
            if name.startswith("BOOT-INF/lib/") and name.endswith(".jar"):
                with ZipFile(io.BytesIO(boot.read(name))) as nested:
                    for member in required.intersection(nested.namelist()):
                        require(member not in found, f"Duplicate runtime class: {member}")
                        found[member] = name
        require(required == found.keys(), f"Incomplete boot jar; missing {required - found.keys()}")
    digest = hashlib.sha256()
    with jar.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"path": str(jar), "sha256": digest.hexdigest(), "runtimeClasses": found}


class ShadowHarness:
    def __init__(self, root: Path, java: Path, output: Path) -> None:
        self.root, self.java, self.output = root.resolve(), java.resolve(), output.resolve()
        module = self.root / "Saurons/Tres/shadow-framework-system"
        version = ET.parse(module / "pom.xml").getroot().find("{http://maven.apache.org/POM/4.0.0}version").text
        self.jar = module / f"target/shadow-framework-system-{version}.jar"
        self.process: subprocess.Popen | None = None
        self._log = None
        self._temporary = None
        self.log_path = self.output / "shadow.log"
        self.heartbeats: Counter[tuple[int, str]] = Counter()
        self._log_position = 0
        self._partial = ""
        self.http_port = 0
        self.grpc_port = 0
        self.offline_timeout = 0.0
        self.artifact = {}

    def prepare(self) -> None:
        require(self.java.is_file(), f"Java not found: {self.java}")
        self.artifact = inspect_boot_jar(self.jar)
        version = subprocess.run([str(self.java), "-version"], capture_output=True, text=True, timeout=15)
        require(version.returncode == 0, "Cannot run Java")
        require(re.search(r'version "11[.\"]', version.stderr) is not None, "Pack runtime requires JDK 11")
        self.artifact["java"] = version.stderr.strip()
        self._temporary = tempfile.TemporaryDirectory(prefix="runtime-", dir=self.output)
        temp = Path(self._temporary.name)
        main = read_config(self.root / "system/setup/config.json5")
        federation = main["System"]["Subsystem"]["SystemFederation"]
        odin = read_config(self.root / federation["KernelOdinLord"])
        odin["scheduler"]["enable"] = False
        for key in ("cycleEngine", "instantaneousEngine", "patrolWatchdog"):
            odin["scheduler"][key]["enable"] = False
        odin["formation"]["enable"] = False
        transport, = [item for item in odin["remoteProcessControl"]["transports"]
                       if item["type"] == "grpc" and item["enable"]]
        require(transport["insecure"] and transport["enableHeartbeat"], "Test requires local insecure gRPC with heartbeat")
        # Preserve actual failure-detection timings; only test dispatch is disabled.
        self.grpc_port = transport["port"]
        self.offline_timeout = (transport["heartbeatIntervalMillis"] * 4 / 1000
                                + transport["keepAliveTimeoutSec"] + 10)
        write_json(temp / "odin.json5", odin)
        federation["KernelOdinLord"] = (temp / "odin.json5").as_posix()
        servgrams = main["MasterOrchestrator"]["Servgrams"]
        spring = read_config(self.root / servgrams["ShadowMasterSpringKernel"])
        self.http_port = spring["server"]["port"]
        spring.setdefault("logging", {}).setdefault("level", {})[GRPC_LOGGER] = "DEBUG"
        write_json(temp / "spring.json5", spring)
        servgrams["ShadowMasterSpringKernel"] = (temp / "spring.json5").as_posix()
        tracer = main["System"]["Tracer"]
        tracer["InfoTracer"] = (self.output / "shadow-system-info.log").as_posix()
        tracer["ErrTracer"] = (self.output / "shadow-system-error.log").as_posix()
        tracer.setdefault("Logging", {}).setdefault("Levels", {})[GRPC_LOGGER] = "DEBUG"
        self.config_path = temp / "config.json5"
        write_json(self.config_path, main)
        ports = {self.http_port, self.grpc_port, 5477}
        for messenger in main["System"]["Middleware"]["Messagers"]["Messagers"].values():
            if messenger.get("Enable") and messenger.get("IsRecipient"):
                ports.add(messenger["port"])
        for port in ports:
            with socket.socket() as sock:
                sock.settimeout(0.5)
                require(sock.connect_ex(("127.0.0.1", port)) != 0,
                        f"Port {port} already in use; will not stop or reuse an existing server")

    def start(self) -> None:
        self._log = self.log_path.open("wb")
        command = [str(self.java), "-Dfile.encoding=UTF-8", "-jar", str(self.jar), f"config={self.config_path}"]
        self.process = subprocess.Popen(command, cwd=self.root, stdout=self._log, stderr=subprocess.STDOUT,
                                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)

    def check(self) -> None:
        require(self.process is not None, "Server was not started")
        if self.process.poll() is not None:
            raise RuntimeError(f"Shadow exited with {self.process.returncode}; inspect {self.log_path}")

    def heartbeat_count(self, client_id: int, session: str) -> int:
        with self.log_path.open("r", encoding="utf-8", errors="replace") as source:
            source.seek(self._log_position)
            text = self._partial + source.read()
            self._log_position = source.tell()
        lines = text.split("\n")
        self._partial = lines.pop()
        for line in lines:
            match = re.search(r"\[GrpcControl\] \[Heartbeat\].*ClientId: `(\d+)`, Session: `([^`]+)`", line)
            if match:
                self.heartbeats[(int(match[1]), match[2])] += 1
        return self.heartbeats[(client_id, session)]

    def close(self) -> dict:
        result = {"started": self.process is not None}
        try:
            if self.process is not None:
                if self.process.poll() is None:
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        self.process.wait(timeout=10)
                result.update(pid=self.process.pid, returncode=self.process.returncode, exited=True)
        finally:
            if self._log is not None:
                self._log.close()
            if self._temporary is not None:
                self._temporary.cleanup()
        return result
