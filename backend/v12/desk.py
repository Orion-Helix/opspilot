"""Serve the exported workspace and real in-memory FastAPI app on one loopback port."""
from pathlib import Path
import os
import secrets
import sys
import threading
import webbrowser

from launch import DATA, ENV, ROOT, write_json

sys.path.insert(0, str(ROOT / "backend"))


def main():
    import demo
    os.environ.update(ENV)
    demo.configure()
    os.environ.update(LOCAL_EXTRACT_ONLY="true", FULL_STACK="false", OLLAMA_CPU="true",
                      PI_RUNTIME_ENABLED="false", HOST="127.0.0.1",
                      UPLOAD_STORAGE_DIR=str(DATA / "uploads"))
    from app.main import app
    from fastapi.staticfiles import StaticFiles
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    import uvicorn

    port = int(sys.argv[1])
    url = f"http://127.0.0.1:{port}/"
    owner = secrets.token_hex(16)
    state = DATA / f"desk-{port}.json"
    signal = DATA / f"stop-{owner}"
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    version = "12.0"
    if os.environ.get("OPSPILOT_DESK_VERSION") == "14":
        from v14.api import router
        app.include_router(router)
        version = "14.0"
    if os.environ.get("OPSPILOT_DESK_VERSION") == "15":
        from v15.api import router, readonly
        app.include_router(router)
        version = "15.0"
        app.state.trial_readonly = os.environ.get("OPSPILOT_TRIAL_READONLY")=="1"
        if app.state.trial_readonly:
            readonly(app)
    if os.environ.get("OPSPILOT_DESK_VERSION") == "16":
        from v16.api import router, readonly
        app.include_router(router)
        version = "16.0"
        app.state.trial_readonly = True
        readonly(app)
    if os.environ.get("OPSPILOT_DESK_VERSION") == "17":
        from v17.api import router, readonly
        app.include_router(router)
        version = "17.0"
        app.state.trial_readonly = True
        readonly(app)
    if os.environ.get("OPSPILOT_DESK_VERSION") == "18":
        from v18.api import router, readonly
        app.include_router(router)
        version = "18.0"
        app.state.trial_readonly = True
        readonly(app)
    app.state.desk_version = version

    @app.get("/v12/instance", include_in_schema=False)
    async def instance():
        return {"instance": owner, "version": version, "trial": getattr(app.state,"trial_readonly",False)}

    app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", None) != "/"]
    app.mount("/", StaticFiles(directory=ROOT / "web/out", html=True), name="desk")
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False))
    done = threading.Event()

    def monitor():
        while not done.wait(.15):
            if not server.started:
                continue
            write_json(state, dict(instance=owner, pid=os.getpid()))
            print(f"V{version.split('.')[0]} READY {url}  CPU / local runbooks / in-memory", flush=True)
            if "--open" in sys.argv:
                webbrowser.open(url)
            while not done.wait(.2):
                if signal.exists():
                    server.should_exit = True
                    return
            return

    watcher = threading.Thread(target=monitor, daemon=True)
    watcher.start()
    try:
        server.run()
        if not server.started:
            raise SystemExit("Server failed to start")
    finally:
        from launch import read_json
        done.set()
        watcher.join(2)
        if read_json(state).get("instance") == owner:
            state.unlink(missing_ok=True)
        signal.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
