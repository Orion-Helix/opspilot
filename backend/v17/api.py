"""A single display endpoint. No raw sources, signatures, identifiers or file parameters."""
from functools import lru_cache
from hashlib import sha256
import json
from fastapi import APIRouter,Depends,HTTPException
from starlette.responses import JSONResponse
from v14.api import access
from .inputs import OUT

router=APIRouter(prefix="/demo/v17",dependencies=[Depends(access)])
GET={"/","/index.html","/index.txt","/favicon.ico","/readyz","/healthz","/demo/status",
     "/v12/instance","/demo/v17/evidence"}
PINS={"clock":"193b1c288a5e294daae7bf30a732d9c8032ec71e9bbc6647a8f30c7b0d1a57f6",
      "reconciliation":"3394d923855015288ca7254ecb0452b9d18148badabaca91c1044e9c097adeca",
      "reviews":"62cb8024c7f251a86c0d806f446a4e8d6df93dd52c77a9da4a1b478186b4a133"}


def readonly(app):
    @app.middleware("http")
    async def gate(request,call_next):
        p=request.url.path
        allowed=request.method in ("HEAD","GET") and (p in GET or p.startswith("/_next/"))
        if not allowed and not (p=="/api/v1/auth/login" and request.method=="POST"):
            return JSONResponse({"detail":"只读工作台未开放此操作。"},status_code=403)
        result=await call_next(request)
        if p.startswith(("/api/","/demo/")):
            result.headers["Cache-Control"]="no-store"
        return result


@router.get("/evidence")
def load():
    result={}
    try:
        for label,pin in PINS.items():
            blob=(OUT/(label+".json")).read_bytes()
            if sha256(blob).hexdigest()!=pin:
                raise ValueError
            result[label]=json.loads(blob)
    except (OSError,ValueError):
        raise HTTPException(503,"只读归档校验失败，已停止展示。") from None
    return result
