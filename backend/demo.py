"""Start the self-contained OpsPilot interview workspace on loopback."""
import argparse
import os
from pathlib import Path
import secrets
import threading
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[1]


def configure():
    os.environ.update(
        LOCAL_DEMO="true", STORAGE_MODE="memory", VECTOR_BACKEND="memory", EMBEDDING_PROVIDER="hash",
        RERANKER_ENABLED="false", PI_AGENT_ENABLED="false", SERVICE_AGENTS_ENABLED="false",
        SEED_DEMO_USERS="true", AUTH_SECRET=secrets.token_urlsafe(36), LOG_LEVEL="INFO",
        DEEPSEEK_API_KEY="", RELAY_API_KEY="", INTERNAL_API_TOKEN="", SERVICE_DOMAIN_ID="",
        UPLOAD_STORAGE_DIR=str(ROOT / "data" / "uploads"), CORS_ORIGINS="",
    )


def ready(url):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url + "/demo/status", timeout=2) as r:
            return b'"opspilot"' in r.read()
    except OSError:
        return False


def browser_when_ready(url):
    for _ in range(90):
        if ready(url):
            webbrowser.open(url)
            return
        time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--api-only", action="store_true")
    args = parser.parse_args()
    url = f"http://127.0.0.1:{args.port}"
    if ready(url):
        if args.open:
            webbrowser.open(url)
        print("OpsPilot is already running at", url)
        return
    configure()
    import uvicorn
    from fastapi.staticfiles import StaticFiles
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    from app.main import app
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    if not args.api_only:
        dist = ROOT / "web" / "out"
        if not (dist / "index.html").is_file():
            raise SystemExit("Missing static web build. Run Build.cmd first.")
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", None) != "/"]
        app.mount("/", StaticFiles(directory=dist, html=True), name="demo_web")
    print(f"\nOpsPilot  {url}    Ctrl+C to stop\n", flush=True)
    if args.open:
        threading.Thread(target=browser_when_ready, args=(url,), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
