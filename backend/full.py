"""Windows + Docker data services + native Ollama / pi Agent. No remote providers."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import webbrowser
import threading
import httpx

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
COMPOSE = ["docker", "compose", "-f", "compose.local.yml"]
GLM = "opspilot-glm4:9b-8k"


def config(test=False):
    DATA.mkdir(exist_ok=True)
    credentials = DATA / "local-secrets.json"
    if not credentials.exists():
        with credentials.open("x", encoding="utf-8") as f:
            json.dump({k:secrets.token_hex(32) for k in ("OPS_REDIS","OPS_MONGO","AUTH_SECRET","INTERNAL_API_TOKEN")}, f)
    keys = json.loads(credentials.read_text(encoding="utf8"))
    port = 8781 if test else 8780
    pi_port = 18101 if test else 18100
    name = "opspilot_qa" if test else "opspilot_local"
    os.environ.update(**keys, LOCAL_DEMO="true", FULL_STACK="true", STORAGE_MODE="mongo",
        MONGODB_DB=name, MONGODB_URI="mongodb://opspilot:"+keys["OPS_MONGO"]+"@127.0.0.1:27028/?authSource=admin",
        REDIS_ADDR="redis://:"+keys["OPS_REDIS"]+"@127.0.0.1:16380", REDIS_DB="12" if test else "11",
        VECTOR_BACKEND="mongo", EMBEDDING_PROVIDER="ollama", EMBEDDING_MODEL="bge-m3:latest", EMBEDDING_DIM="1024",
        RERANKER_ENABLED="false", PI_AGENT_ENABLED="true", SERVICE_AGENTS_ENABLED="false",
        PI_AGENT_URL=f"http://127.0.0.1:{pi_port}", OLLAMA_MODEL=GLM, OLLAMA_CPU="false",
        SEED_DEMO_USERS="true", SERVICE_DOMAIN_ID="", CORS_ORIGINS="", DEEPSEEK_API_KEY="", RELAY_API_KEY="",
        LOG_LEVEL="INFO", UPLOAD_STORAGE_DIR=str(DATA/name/"uploads"), LOOP_PHASE="human_in_loop",REVIEW_QUESTION_COUNT="1" if test else "3",
        ASYNC_STREAM_NAME=name+":jobs", LOOP_GRAY_PERCENT="0.5" if test else "0.1",
        LOOP_ROLLBACK_MIN_SAMPLES="2" if test else "10")
    return port, pi_port


def prepare():
    if subprocess.run(["docker","info"], capture_output=True).returncode:
        subprocess.run(["docker","desktop","start","--timeout","120"],check=True)
    subprocess.run(COMPOSE+["up","-d","--wait","--wait-timeout","100"],check=True)
    base = "http://127.0.0.1:11434"
    with httpx.Client(trust_env=False,timeout=120) as h:
        try:
            h.get(base+"/api/version").raise_for_status()
        except httpx.ConnectError:
            subprocess.Popen(["ollama","serve"],creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
                             stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            time.sleep(4)
        available = [m["name"] for m in h.get(base+"/api/tags").raise_for_status().json()["models"]]
        for model in ("glm4:9b","bge-m3:latest"):
            if model not in available:
                subprocess.run(["ollama","pull",model],check=True)
        if GLM not in available:
            h.post(base+"/api/create",json={"model":GLM,"from":"glm4:9b","stream":False,
                "parameters":{"num_ctx":8192}}).raise_for_status()
        h.post(base+"/api/chat", json={"model":GLM,"stream":False,"keep_alive":"30m",
            "messages":[{"role":"user","content":"Reply OK"}],
            "options":{"num_gpu":99,"num_ctx":8192,"num_predict":5}}).raise_for_status()
        h.post(base+"/api/embed",json={"model":"bge-m3:latest","input":"OpsPilot",
            "keep_alive":"30m","options":{"num_gpu":99}}).raise_for_status()
        models=h.get(base+"/api/ps").json()["models"]
        for m in (GLM,"bge-m3:latest"):
            if not any(v["name"]==m and v.get("size_vram",0)>0 for v in models):
                raise RuntimeError(f"{m} is not on GPU. Check ollama ps and free GPU memory.")
    subprocess.run(["ollama","ps"],check=True)


def start_pi(port, pi_port):
    env={**os.environ, "HOST":"127.0.0.1","PORT":str(pi_port),"BACKEND_URL":f"http://127.0.0.1:{port}",
         "OPSPILOT_LOCAL_MODEL":GLM,"OLLAMA_API_KEY":"ollama"}
    pi=subprocess.Popen(["node","services/pi-agent/dist/index.js"], env=env,
                        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    try:
        with httpx.Client(timeout=2,trust_env=False) as h:
            for _ in range(50):
                if pi.poll() is not None:
                    raise RuntimeError("pi-agent exited")
                try:
                    health=h.get(env["PI_AGENT_URL"]+"/health").raise_for_status().json()
                    if health["provider"]=="ollama":
                        return pi
                except httpx.HTTPError:
                    pass
                time.sleep(.3)
        raise RuntimeError("pi-agent not ready")
    except BaseException:
        pi.terminate()
        raise


def run():
    os.chdir(ROOT)
    parser=argparse.ArgumentParser()
    parser.add_argument("--test",action="store_true")
    parser.add_argument("--open",action="store_true")
    parser.add_argument("--prepare",action="store_true")
    parser.add_argument("--stop",action="store_true")
    parser.add_argument("--skip-prepare",action="store_true")
    args=parser.parse_args()
    port,pi_port=config(args.test)
    url=f"http://127.0.0.1:{port}"
    stop=DATA/f"stop-{port}"
    if args.stop:
        stop.touch()
        return
    if not args.prepare:
        try:
            with httpx.Client(trust_env=False,timeout=4) as h:
                if h.get(url+"/demo/status").json().get("full"):
                    print("OpsPilot running",url)
                    if not args.skip_prepare: prepare()
                    if args.open: webbrowser.open(url)
                    return
        except httpx.ConnectError:
            pass
    if not args.skip_prepare: prepare()
    if args.prepare: return
    stop.unlink(missing_ok=True)
    pi=start_pi(port,pi_port)
    try:
        import uvicorn
        from app.main import app
        from fastapi.staticfiles import StaticFiles
        from starlette.middleware.trustedhost import TrustedHostMiddleware
        app.add_middleware(TrustedHostMiddleware,allowed_hosts=["127.0.0.1","localhost"])
        app.router.routes[:]=[r for r in app.router.routes if getattr(r,"path",None)!="/"]
        app.mount("/",StaticFiles(directory=ROOT/"web"/"out",html=True),name="web")
        server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,access_log=False))
        def watch():
            opened=False
            while not server.should_exit:
                if stop.exists() or pi.poll() is not None:
                    server.should_exit=True
                    return
                if args.open and server.started and not opened:
                    opened=True
                    webbrowser.open(url)
                time.sleep(.5)
        threading.Thread(target=watch,daemon=True).start()
        print("OpsPilot full stack:",url, flush=True)
        server.run()
        if not server.started:
            sys.exit(1)
    finally:
        if pi.poll() is None:
            pi.terminate()
            pi.wait(timeout=10)
        stop.unlink(missing_ok=True)


if __name__ == "__main__":
    run()
