"""Loopback V16. Read sealed, simulated inputs and a public statement aggregate only."""
from functools import lru_cache
import re
from fastapi import APIRouter, Depends, HTTPException, Query
from starlette.responses import JSONResponse
from v14.api import access
from .verify import get,OUT,BENCH,source
from .engine import replay,fingerprint,ROUTES

router=APIRouter(prefix="/demo/v16",dependencies=[Depends(access)])
STATIC={"/","/index.html","/favicon.ico","/index.txt","/readyz","/healthz","/demo/status",
        "/v12/instance","/demo/v16/catalog"}


def readonly(app):
    @app.middleware("http")
    async def gate(request,call_next):
        path=request.url.path
        allowed=request.method in ("HEAD","GET") and (path in STATIC or
            path.startswith("/_next/") or re.fullmatch(r"/demo/v16/view/[0-9a-f]{24}",path))
        if not allowed and not (request.method=="POST" and path=="/api/v1/auth/login"):
            return JSONResponse({"detail":"只读实例，禁止写入与其他业务操作。"},status_code=403)
        response=await call_next(request)
        if path.startswith(("/api/","/demo/")):
            response.headers["Cache-Control"]="no-store"
        return response


@lru_cache(maxsize=1)
def archive():
    try:
        docs=get(BENCH/"public.json")
        bank,scenes=get(OUT/"bank.json"),get(OUT/"scenes.json")
        if (fingerprint(docs)!="1d094810901bfcd03b7fa97a8f7dbf5a281f1228b9ec2d51c3c00d83db69fcfd" or
            source()!="ceb8d1fdb2b55ba8dee803a6c81b353073c52f663d56d34d13d8e51006b3b6b9" or
            fingerprint(bank)!="261609359b3dfcb4fa1d4aefa71de848f68af31e4309081dd74de3263d426817" or
            fingerprint(scenes)!="69b956450a735ccb59262e3e5a93d02b17bbee940233c010459c8fcf14f6ff9e"):
            raise ValueError("changed")
        return docs,dict(bank=bank,scenes=scenes)
    except (OSError,KeyError,ValueError,TypeError):
        raise HTTPException(503,"本机归档校验失败，已停止判断。") from None


@router.get("/catalog")
def catalog():
    return archive()[1]


@router.get("/view/{key}")
def view(key:str,rounds:int=Query(ge=1,le=4)):
    doc=archive()[0].get(key)
    if not doc:
        raise HTTPException(404,"没有此案例。")
    rows=doc["rows"][:rounds]
    steps=replay(dict(header=doc["header"],rows=rows))
    for step,row in zip(steps,rows,strict=True):
        step.pop("ticket")
        step["cut_us"]=row["cut"]-row["request"]
        step["received_us"]={k:(row["timing"][k]["receive"]-row["request"]
            if step["availability"][k] not in ("late","missing") else None) for k in ROUTES}
    return dict(steps=steps,simulation=True,readonly=True)
