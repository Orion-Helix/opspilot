"""V12 bootstrap. Standard library only until the environment is ready."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "v12"
PY = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
NPM = "npm.cmd" if os.name == "nt" else "npm"
HERE = Path(__file__).resolve().parent
PORT = 8812
EDITION = {"14":"V14","15":"V15","16":"V16","17":"V17","18":"V18"}.get(os.environ.get("OPSPILOT_DESK_VERSION"),"V12")
TRIAL = EDITION in ("V16","V17","V18") or (EDITION=="V15" and os.environ.get("OPSPILOT_TRIAL_READONLY")=="1")
ENV = dict(CUDA_VISIBLE_DEVICES="-1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1",
           OPENBLAS_NUM_THREADS="1", RAYON_NUM_THREADS="1", UV_THREADPOOL_SIZE="1",
           NEXT_TELEMETRY_DISABLED="1", NODE_OPTIONS="--v8-pool-size=1",
           PYTHONUTF8="1", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
           PYTHONPATH="", npm_config_maxsockets="5", npm_config_fetch_retries="2")


def call(*cmd, cwd=ROOT, **env):
    subprocess.run([str(s) for s in cmd], cwd=cwd, env={**os.environ, **env}, check=True)


def fingerprint(files):
    h = hashlib.sha256()
    for p in sorted(files):
        h.update(p.relative_to(ROOT).as_posix().encode())
        h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def read_json(path):
    try:
        obj = json.loads(path.read_bytes())
        return obj if isinstance(obj, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, value):
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(value, indent=2), encoding="utf8")
    tmp.replace(path)


@contextmanager
def exclusive():
    # The OS releases this file lock even after interruption.
    with (DATA / "build.lock").open("a+b") as f:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def prepare():
    required = ["backend/full.py", "backend/app/main.py", "backend/requirements-demo.txt",
                "backend/scripts/lab_verify.py", "backend/scripts/verify_v3.py",
                "backend/scripts/verify_v4.py", "backend/scripts/verify_v4_demo.py",
                "web/src/components/LocalDesk.tsx", "web/package-lock.json",
                "services/pi-agent/package-lock.json"]
    missing = [n for n in required if not (ROOT / n).is_file()]
    if not list((ROOT / "runbook_files").rglob("*.md")):
        missing.append("runbook_files/*.md")
    if missing:
        raise RuntimeError("Incomplete source tree: " + ", ".join(missing))
    if not all(shutil.which(x) for x in ("node", NPM)):
        raise RuntimeError("Install Node.js 24 LTS with npm.")
    node = subprocess.check_output(["node", "-p", "process.versions.node"], text=True).strip()
    if tuple(map(int, node.split(".")[:2])) < (22, 19):
        raise RuntimeError("Node.js >=22.19 required, found " + node)
    manifest = DATA / "build.json"
    state = read_json(manifest)
    if not PY.exists():
        print("Creating project virtual environment")
        call(sys.executable, "-m", "venv", ROOT / ".venv")
        state.pop("python", None)
    req = ROOT / "backend/requirements-demo.txt"
    key = fingerprint([req]) + sys.version.split()[0]
    if (state.get("python") != key or
            subprocess.run([PY, "-I", "-c", "import fastapi,uvicorn,httpx,numpy,sklearn,jieba"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode):
        print("Installing pinned Python packages")
        call(PY, "-I", "-m", "pip", "install", "--disable-pip-version-check", "--timeout", "90",
             "--retries", "3", "--progress-bar", "off", "-r", req)
        call(PY, "-I", "-m", "pip", "check")
        state["python"] = key
        write_json(manifest, state)
    for rel, result in (("services/pi-agent", "dist/index.js"), ("web", "out/index.html")):
        folder = ROOT / rel
        dep = fingerprint([folder / "package.json", folder / "package-lock.json"]) + node
        sources = [folder / "tsconfig.json"]
        if rel == "web":
            sources.append(folder / "next.config.mjs")
        for sub in ("src", "public"):
            sources.extend(x for x in (folder / sub).rglob("*") if x.is_file())
        code = dep + fingerprint(sources)
        old = state.get(rel, {})
        installed = folder / "node_modules" / ("next" if rel == "web" else "fastify") / "package.json"
        reinstall = old.get("deps") != dep or not installed.exists()
        if reinstall:
            print("Installing", rel, "from package-lock.json")
            call(NPM, "ci", "--no-fund", "--no-audit", "--ignore-scripts", cwd=folder)
        products = old.get("files", {})
        intact = products and result in products and all(
            (folder / p).is_file() and hashlib.sha256((folder / p).read_bytes()).hexdigest() == d
            for p, d in products.items())
        if reinstall or old.get("code") != code or not intact:
            print("Building", rel)
            call(NPM, "run", "build", cwd=folder, OPSPILOT_EXPORT="1", NEXT_PUBLIC_LOCAL_DESK="1")
            if not (folder / result).is_file():
                raise RuntimeError("Missing build output: " + result)
            products = {p.relative_to(folder).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in (folder / result).parent.rglob("*") if p.is_file()}
            state[rel] = dict(deps=dep, code=code, files=products)
            write_json(manifest, state)
    print("Build ready. Python", sys.version.split()[0], "Node", node)


def get_instance(port):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                f"http://127.0.0.1:{port}/v12/instance", timeout=1.5) as r:
            info = json.load(r)
            return info.get("instance") if (info.get("version")==EDITION[1:]+".0" and
                                             bool(info.get("trial"))==TRIAL) else None
    except (OSError, ValueError, AttributeError):
        return None


def active(port):
    owner = read_json(DATA / f"desk-{port}.json").get("instance")
    return owner if (isinstance(owner, str) and re.fullmatch("[a-f0-9]{32}", owner)
                     and owner == get_instance(port)) else None


def stop(port):
    owner = active(port)
    if not owner:
        print(f"No running {EDITION} desk owned by this copy.")
        return
    (DATA / f"stop-{owner}").touch()
    for _ in range(100):
        time.sleep(.15)
        if not active(port):
            print(f"{EDITION} stopped.")
            return
    raise RuntimeError(f"Timed out waiting for {EDITION} shutdown.")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("start", "check", "stop", "build"))
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args()
    if not 1 <= args.port <= 65535:
        p.error("Invalid TCP port")
    os.chdir(ROOT)
    DATA.mkdir(exist_ok=True, parents=True)
    os.environ.update(ENV)
    if args.action == "stop":
        return stop(args.port)
    if args.action == "start":
        if active(args.port):
            url = f"http://127.0.0.1:{args.port}/"
            print("Already running", url)
            if not args.no_browser:
                webbrowser.open(url)
            return
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", args.port))
            except OSError:
                raise RuntimeError(f"Port {args.port} busy. Use --port <free-port>.")
    with exclusive():
        prepare()
    if args.action == "start":
        call(PY, "-u", "-B", HERE / "desk.py", args.port,
             *(["--open"] if not args.no_browser else []))
    if args.action == "check":
        call(PY, "-u", "-B", HERE / "check.py")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"{EDITION} failed: {exc}")
