"""Exercise the Windows entry points in a newly extracted V12 source tree."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.request

from launch import DATA, ENV, ROOT, active, write_json

ABSENT = (".venv", "web/out", "web/node_modules", "web/.next", "services/pi-agent/node_modules",
          "services/pi-agent/dist", "data", ".env")
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def expect(ok, message):
    if not ok:
        raise RuntimeError(message)


def cmd(action, *args):
    return ["cmd.exe", "/d", "/c", f"{action}-OpsPilot-V12.cmd", *map(str, args)]


def run(action, *args, success=True):
    result = subprocess.run(cmd(action, *args), cwd=ROOT, capture_output=True,
                            encoding="utf-8", errors="replace", timeout=300)
    expect((result.returncode == 0) == success, f"{action}: {result.stdout[-800:]} {result.stderr[-800:]}")
    return result.stdout + result.stderr


def check_start(port, phase, timeout):
    start = time.monotonic()
    log = DATA / (phase + ".log")
    flags = ["--no-browser", "--port", port]
    with log.open("wb") as f:
        proc = subprocess.Popen(cmd("Start", *flags), cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
        try:
            while not active(port):
                expect(proc.poll() is None and time.monotonic() - start < timeout, f"Check {log}")
                time.sleep(.2)
            url = f"http://127.0.0.1:{port}"
            with HTTP.open(url + "/readyz", timeout=5) as r:
                expect(json.load(r)["status"] == "ready", "Readiness failed")
            with HTTP.open(url, timeout=5) as r:
                expect(b"/_next/" in r.read(), "Missing frontend")
            with HTTP.open(url + "/demo/status", timeout=5) as r:
                mode = json.load(r)
                expect(mode["mode"] == "cpu-extract" and mode["cpu"], "Unexpected profile")
            elapsed = round(time.monotonic()-start, 3)
            print(phase, elapsed, "s", flush=True)
            identity = active(port)
            expect(identity and "Already running" in run("Start", *flags) and active(port) == identity,
                   "Duplicate startup")
        finally:
            if active(port):
                run("Stop", "--port", port)
            expect(proc.wait(timeout=30) == 0 and not active(port), "Did not stop cleanly")
    text = log.read_text(encoding="utf-8", errors="replace")
    stages = ["Creating project virtual environment", "Installing pinned Python packages",
              "Installing services/pi-agent", "Building services/pi-agent", "Installing web", "Building web"]
    expect(all((stage in text) == (phase == "cold") for stage in stages), "Unexpected build steps")
    return {"ready_seconds": elapsed, "same_instance_on_repeat": True, "shutdown": True,
            "installed_and_built": phase == "cold", "mode": mode["mode"]}


def main():
    expect(os.name == "nt", "Windows required")
    expect(not any((ROOT / f).exists() for f in ABSENT), "Use a newly extracted source package")
    os.environ.update(ENV, OPSPILOT_NONINTERACTIVE="1", NODE_PATH="", PIP_CONFIG_FILE="NUL")
    os.environ.pop("PYTHONHOME", None)
    DATA.mkdir(parents=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.listen()
        refusal = run("Start", "--no-browser", "--port", port, success=False)
        expect("busy" in refusal and s.getsockname()[1] == port, "Port collision")
    result = {"initially_absent": list(ABSENT), "busy_port_refused": True, "port": port}
    result["cold"] = check_start(port, "cold", 1800)
    result["warm"] = check_start(port, "warm", 120)
    run("Check")
    result["acceptance"] = json.loads((DATA / "check.json").read_bytes())
    write_json(DATA / "clean-start.json", result)
    print("PASS", DATA / "clean-start.json")


if __name__ == "__main__":
    main()
