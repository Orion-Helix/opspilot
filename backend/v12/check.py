"""Acceptance on loopback, with temporary demo accounts and no model calls."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import hashlib

import httpx

from launch import ROOT, DATA, HERE, PY, active, stop, write_json
sys.path.insert(0, str(ROOT / "backend"))
import full

ORIGINAL = {
    "backend/full.py", "backend/scripts/lab_verify.py", "backend/scripts/verify_v3.py",
    "backend/scripts/verify_v4.py", "backend/scripts/verify_v4_demo.py",
}


def require(value, label):
    if not value:
        raise RuntimeError(label)


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def execute(*cmd):
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace",
                            timeout=180)
    if result.returncode:
        raise RuntimeError(f"{cmd[0]} failed: {result.stderr[-2400:]} {result.stdout[-600:]}")
    return result.stdout.strip()


@contextmanager
def server(folder):
    port = free()
    t = time.monotonic()
    with (folder / "desk.log").open("w", encoding="utf-8") as log:
        proc = subprocess.Popen([PY, "-B", "-u", HERE / "desk.py", str(port)], cwd=ROOT,
                                stdout=log, stderr=subprocess.STDOUT)
        try:
            while time.monotonic() - t < 90:
                if proc.poll() is not None:
                    raise RuntimeError(f"Startup failed. See {folder / 'desk.log'}")
                if active(port):
                    yield port, round(time.monotonic()-t, 3)
                    return
                time.sleep(.2)
            raise TimeoutError("Desk timeout")
        finally:
            try:
                if active(port):
                    stop(port)
                proc.wait(timeout=10)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=10)


def pi(port):
    agent_port = free()
    base = f"http://127.0.0.1:{agent_port}"
    os.environ.update(PI_AGENT_URL=base, INTERNAL_API_TOKEN=secrets.token_hex(32),
                      DEEPSEEK_API_KEY="", RELAY_API_KEY="", LOOP_ENABLED="false")
    proc = full.start_pi(port, agent_port)
    try:
        with httpx.Client(base_url=base, trust_env=False) as h:
            info = h.get("/health").raise_for_status().json()
            require(info["service"] == "opspilot-pi-agent" and info["completed"] == {}, "sidecar identity")
            reject = h.post("/v1/agent/run",json={})
            require(reject.status_code == 401, "Unauthenticated Pi request")
            invalid = h.post("/v1/agent/run",headers={"x-internal-token":os.environ["INTERNAL_API_TOKEN"]},json={})
            require(invalid.status_code == 400, "Authenticated Pi validation")
        return {"health": info["status"], "unauthenticated":401, "validated":400, "model_calls":0}
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=10)


def probes(port, folder):
    base = f"http://127.0.0.1:{port}"
    with httpx.Client(base_url=base,trust_env=False,timeout=10) as h:
        require(h.get("/readyz").json()["status"]=="ready", "not ready")
        require("/_next/" in h.get("/").raise_for_status().text, "web bundle")
        mode=h.get("/demo/status").raise_for_status().json()
        require(mode["mode"]=="cpu-extract" and mode["cpu"] and not mode["full"], "profile")
        require(mode["domains"]==7 and mode["documents"]>=8, "boot data")
        require(h.get("/demo/library").status_code==401, "anonymous document access")
        require(h.get("/healthz",headers={"Host":"untrusted.invalid"}).status_code==400, "host filter")
        login=h.post("/api/v1/auth/login",json={"username":"k8s_owner","password":"admin123"}).raise_for_status().json()
        docs=h.get("/demo/library",headers={"Authorization":"Bearer "+login["data"]["token"]}).raise_for_status().json()
        require(docs and {d["domain"] for d in docs}=={"service_k8s"}, "domain isolation")
    output = folder / "qa.json"
    execute(PY, "-B","backend/scripts/check_demo.py","--port",str(port),"--limit","10","--output",output)
    rows=json.loads(output.read_bytes())["samples"]
    require(len(rows)==10 and all(r["citations_valid"] and r["domain_hit"] and r["generation"]=="extract" for r in rows),
            "document citation regression")
    print("API, domain isolation and 10 citation checks passed",flush=True)
    browser=json.loads(execute("node","web/scripts/v12-check.mjs",base))
    return dict(status=mode, document_questions=len(rows), scope="service_k8s", browser=browser)


def main():
    DATA.mkdir(exist_ok=True,parents=True)
    os.chdir(ROOT)
    source=read_sources()
    execute(PY, "-B","backend/full.py","--help")
    frozen=execute(PY,"-B","backend/scripts/check_v4.py","--offline")
    with tempfile.TemporaryDirectory(dir=DATA) as temp:
        folder=Path(temp)
        with server(folder) as (port, seconds):
            evidence=probes(port,folder)
            sidecar=pi(port)
        require(not active(port),"service still active")
    out=dict(python=sys.version.split()[0],node=execute("node","--version"),source=source,
             frozen=frozen,ready_seconds=seconds,shutdown=True,pi=sidecar,**evidence)
    write_json(DATA/"check.json",out)
    print(json.dumps(out,ensure_ascii=False))


def read_sources():
    hashes=json.loads((HERE/"restored.json").read_bytes())["files"]
    require(set(hashes)==ORIGINAL, "restore inventory")
    for name, expected in hashes.items():
        require(hashlib.sha256((ROOT/name).read_bytes().replace(b"\r\n",b"\n")).hexdigest()==expected,
                "Changed restored file: "+name)
    return len(hashes)


if __name__=="__main__":
    main()
