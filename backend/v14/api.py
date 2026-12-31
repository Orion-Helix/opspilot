"""Local authenticated, read-only diagnosis. Never consume labels or saved predictions."""
from functools import lru_cache
import json
import re
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from app.api.deps import require_user
from .base import OUT, digest, read
from .engine import stream


async def access(user: dict = Depends(require_user)):
    if user.get("service_domain_id") or user.get("role") not in ("admin","engineer"):
        raise HTTPException(403,"该身份没有跨域核验权限。")
    return user


router = APIRouter(prefix="/demo/v14", dependencies=[Depends(access)])


@lru_cache(maxsize=1)
def dataset():
    h = OUT/"holdout"
    try:
        m = read(h/"manifest.json")
        for source in ("public","tools"):
            if digest(h/(source+".json"))!=m["files"][source]:
                raise ValueError("snapshot drift")
        catalog = read(OUT/"catalog.json")
        alerts, views = read(h/"public.json"),read(h/"tools.json")
        if alerts.keys()!=views.keys() or {k for g in catalog for k in g["ids"]}!=alerts.keys():
            raise ValueError("incomplete archive")
        return catalog,alerts,views
    except (KeyError,OSError,ValueError,TypeError):
        raise HTTPException(503,"本机样例缺失或校验失败，已停止判定。") from None


@router.get("/cases")
def cases():
    return dataset()[0]


def evidence(k):
    _,alerts,views = dataset()
    if not k or k not in alerts:
        raise HTTPException(404,"未找到该核验案例。")
    return alerts[k],views[k]


@router.get("/example/{case_id}")
def example(case_id: str):
    a,v = evidence(case_id)
    # Only share redacted simulation input. A document cannot establish a trusted SQL session.
    return dict(alert=a,view=dict(v,frames=[dict(f,storage=None) for f in v["frames"]]))


class Probe(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    case_id: str | None = Field(None,pattern="^[a-f0-9]{24}$")
    rounds: int = Field(1,ge=1,le=4)
    offline: bool = False
    distrust_processor: bool = False
    document: str | None = Field(None,max_length=65536)


def parse_document(text):
    try:
        doc = json.loads(text)
        a,v = doc["alert"],doc["view"]
        if not all(isinstance(a[k],str) and re.fullmatch("[a-zA-Z0-9_-]{1,64}",a[k])
                   for k in ("trace","span","key","currency")) or type(a["units"]) is not int:
            raise ValueError
        def rows(seq,n=128):
            if not isinstance(seq,list) or len(seq)>n or not all(isinstance(x,dict) for x in seq):
                raise ValueError
        rows(v["journal"])
        rows(v["log"])
        rows(v["frames"],4)
        if not v["frames"] or not isinstance(v["registry"],dict):
            raise ValueError
        for f in v["frames"]:
            f["storage"] = None
            rows(f["books"],8)
            rows(f["checks"],32)
            if type(f["slot"])!=int or not 0<=f["slot"]<=86400000 or not isinstance(f["query"],str):
                raise ValueError
            f["seen"] = f["slot"]
        return a,v
    except (ValueError, IndexError, KeyError, TypeError, RecursionError, OverflowError):
        raise HTTPException(422,"请使用脱敏样例格式，包含告警、服务记录和一至四轮核验证据。") from None


@router.post("/diagnose")
def diagnose(probe: Probe):
    uploaded = probe.document is not None
    if uploaded == bool(probe.case_id):
        raise HTTPException(422,"请选择一个案例或提供一份脱敏记录。")
    a,v = parse_document(probe.document) if uploaded else evidence(probe.case_id)
    offline = uploaded or probe.offline or probe.distrust_processor
    frames = [dict(f,storage=None) if offline else f for f in v["frames"][:probe.rounds]]
    try:
        steps = stream(a,dict(v,frames=frames))
        for step,f in zip(steps,frames,strict=True):
            if probe.distrust_processor:
                step.update(reason="manual_hold",action="manual_review")
                step["answer"].update(payment=None,review=True)
            if step["auto_retry"] or (offline and step["answer"]["payment"] is not None):
                raise HTTPException(409,"只读限制校验失败，已停止判定。")
            step["evidence"] = dict(
                local=[x.get("state") if x.get("state") in ("committed","aborted","pending","accepted")
                       else "invalid" for x in f["books"]],
                incoming=len(f["checks"]),stale=sum(x.get("query")!=f["query"] for x in f["checks"]),
                posting=("unavailable" if not f["storage"] else
                         "recorded" if f["storage"].get("entry") else "pending"))
        return dict(case_id=probe.case_id,source="upload" if uploaded else "sample",offline=offline,
                    total_rounds=len(v["frames"]),steps=steps,engine="crosscheck",auto_retry=False)
    except (IndexError, KeyError, ValueError, TypeError, AttributeError, RecursionError):
        raise HTTPException(422,"证据结构不完整，已停止判定。") from None
