"""健康检查 / 就绪探针。"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz():
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(request: Request):
    container = request.app.state.container
    issues = []
    if container.settings.storage_mode == "mongo" and (container.mongo is None or container.mongo.db is None):
        issues.append("mongodb")
    if container.settings.full_stack:
        from app.full_stack import check_services
        state = await check_services(container)
        issues.extend(k for k in ("mongo","redis","pi") if not state[k])
    if container.settings.storage_mode=="mongo" and getattr(container.session_store,"_redis",None) is None:
        issues.append("redis")
    if issues:
        return JSONResponse(status_code=503, content={"status": "not_ready", "issues": issues})
    return {"status": "ready"}
