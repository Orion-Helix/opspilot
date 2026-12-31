"""Keep the network surface limited to the local, authenticated read-only desk."""
from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.responses import JSONResponse, Response

from v14.api import access
from .core import select, workspace
from .report import FORMATS, render

router = APIRouter(prefix="/demo/v18", dependencies=[Depends(access)])
GET = {"/", "/index.html", "/index.txt", "/favicon.ico", "/readyz", "/healthz",
       "/demo/status", "/v12/instance", "/demo/v18/workspace", "/demo/v18/report"}


def readonly(app):
    @app.middleware("http")
    async def gate(request, call_next):
        path = request.url.path
        read = request.method in ("GET", "HEAD") and (path in GET or path.startswith("/_next/"))
        if not read and not (path == "/api/v1/auth/login" and request.method == "POST"):
            return JSONResponse({"detail": "工作台仅允许只读操作。"}, status_code=403)
        result = await call_next(request)
        if path.startswith(("/api/", "/demo/")):
            result.headers["Cache-Control"] = "no-store"
        return result


@router.get("/workspace")
def snapshot():
    try:
        return workspace()
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "归档校验失败，停止展示和导出。") from None


@router.get("/report")
def report(request: Request, year: str = "all", focus: str = "all",
           party: str = "all", q: str = "", fmt: str = "html"):
    params = request.query_params
    if (fmt not in FORMATS or set(params) - {"year", "focus", "party", "q", "fmt"}
            or len(params.multi_items()) != len(params) or len(q) > 24):
        raise HTTPException(400, "无效参数")
    try:
        data = snapshot()
        scope, rows = select(data, year, focus, party, q)
    except ValueError:
        raise HTTPException(400, "无效筛选") from None
    except LookupError:
        raise HTTPException(404, "无匹配项目") from None
    return Response(render(data, scope, rows, fmt), media_type=FORMATS[fmt],
                    headers={"Content-Disposition": f'attachment; filename="OpsPilot-V18-{len(rows)}.{fmt}"',
                             "X-Content-Type-Options": "nosniff", "X-Report-Rows": str(len(rows))})
