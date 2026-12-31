"""Loopback only. No runtime access to the case assignments or saved answers."""
from functools import lru_cache
from fastapi import APIRouter, Depends, HTTPException
from starlette.responses import JSONResponse
from v14.api import Probe, access, parse_document
from .base import OUT, digest, read
from .engine import stream

router = APIRouter(prefix="/demo/v15", dependencies=[Depends(access)])


class Investigation(Probe):
    issuer_offline: bool = False


def readonly(app):
    """Only public static files, status, ephemeral login, and the V15 reader are available."""
    @app.middleware("http")
    async def restrict(request,next_handler):
        p = request.url.path
        allowed_read = p in {"/","/index.html","/index.txt","/favicon.ico","/demo/status","/readyz",
                             "/healthz","/v12/instance","/demo/v15/cases"} or p.startswith(
                             ("/_next/","/demo/v15/example/"))
        allowed = (request.method in ("GET","HEAD") and allowed_read) or (
                  request.method=="POST" and p in ("/api/v1/auth/login","/demo/v15/diagnose"))
        if not allowed:
            return JSONResponse({"detail":"本机只读试运行仅开放登录与证据核验。"},status_code=403)
        response = await next_handler(request)
        if p.startswith(("/api/","/demo/")):
            response.headers["Cache-Control"]="no-store"
        return response


@lru_cache(maxsize=1)
def dataset():
    h = OUT/"holdout"
    try:
        m = read(h/"manifest.json")
        for source in ("public","tools"):
            if digest(h/(source+".json"))!=m["files"][source]:
                raise ValueError
        catalog,alerts,views = read(OUT/"catalog.json"),read(h/"public.json"),read(h/"tools.json")
        if alerts.keys()!=views.keys() or {k for g in catalog for k in g["ids"]}!=alerts.keys():
            raise ValueError
        return catalog,alerts,views
    except (OSError,KeyError,ValueError,TypeError):
        raise HTTPException(503,"归档数据缺失或已改变，暂停判定。") from None


@router.get("/cases")
def cases():
    return dataset()[0]


def evidence(k):
    _,alerts,views=dataset()
    if not k or k not in alerts:
        raise HTTPException(404,"未找到此案例。")
    return alerts[k],views[k]


@router.get("/example/{case_id}")
def example(case_id: str):
    a,v = evidence(case_id)
    return dict(alert=a,view=dict(v,frames=[dict(f,storage=None,statements=[]) for f in v["frames"]]))


@router.post("/diagnose")
def diagnose(probe: Investigation):
    imported = probe.document is not None
    if imported==bool(probe.case_id):
        raise HTTPException(422,"请选择单个样例或导入一份脱敏记录。")
    a,v = parse_document(probe.document) if imported else evidence(probe.case_id)
    unavailable = imported or probe.offline or probe.distrust_processor
    no_third = imported or probe.issuer_offline
    frames = []
    for original in v["frames"][:probe.rounds]:
        f = dict(original)
        if unavailable:
            f["storage"]=None
        if no_third:
            f["statements"]=[]
        frames.append(f)
    try:
        steps=stream(a,dict(v,frames=frames))
        for step,f in zip(steps,frames,strict=True):
            if probe.distrust_processor or imported:
                step.update(reason="manual_hold" if probe.distrust_processor else "uploaded",action="manual_review")
                step["answer"].update(payment=None,review=True)
            if step["auto_retry"] or ((unavailable or no_third) and step["answer"]["payment"] is not None):
                raise HTTPException(409,"证据不完整，已中止终态判定。")
            step["evidence"]=dict(
                local=[x.get("state") if x.get("state") in ("committed","aborted","pending","accepted")
                       else "invalid" for x in f["books"]],
                incoming=len(f["checks"]),stale=sum(x.get("query")!=f["query"] for x in f["checks"]),
                posting="unavailable" if not f["storage"] else "recorded" if f["storage"].get("entry") else "pending",
                statements=len(f["statements"]))
        return dict(case_id=probe.case_id,source="upload" if imported else "sample",
                    engine="three_way",steps=steps,total_rounds=len(v["frames"]),auto_retry=False,
                    offline=unavailable,issuer_offline=no_third)
    except (KeyError,ValueError,TypeError,IndexError,AttributeError,RecursionError):
        raise HTTPException(422,"证据结构有误，已停止判定。") from None
