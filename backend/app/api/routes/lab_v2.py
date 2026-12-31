"""V2. All remote observations are restricted to the dedicated namespaced viewer."""
import asyncio,time,uuid,json
from fastapi import APIRouter,Depends,Request,HTTPException
from pydantic import BaseModel,Field
from typing import Literal
from app.api.deps import require_user
from app.integrations import lab_reader as lab
from app.local_demo import expand_documents
from app.full_stack import audit
from app.retrieval.arena import Arena
router=APIRouter(prefix="/demo/v2")
gate=asyncio.Lock()

class Search(BaseModel):
    query:str=Field(min_length=1,max_length=260)
class Inspect(BaseModel):
    mode:Literal["count","triage"]="triage"

def scope(user):
    if user.get("service_domain_id") not in (None,"","service_k8s"):
        raise HTTPException(403,"该身份无权查看 Kubernetes 演练")

async def investigate(c,mode,source=lab):
    start=time.perf_counter()
    steps=[]
    async def step(name,fn):
        t=time.perf_counter()
        item=dict(tool=name,utc=lab.now())
        steps.append(item)
        try:
            value=await fn
            item["ok"]=True
            return value
        except Exception as e:
            item.update(ok=False,error=type(e).__name__)
            raise
        finally:item["ms"]=round(1000*(time.perf_counter()-t),1)
    out=dict(_id="lab_"+uuid.uuid4().hex,namespace=lab.NS,mode=mode,steps=steps,
        checked=False,executed=False,observed=lab.now(),error="",answer="")
    try:
        async with source.client() as h:
            snapshot=await step("k8s.pods",source.pods(h))
            out["snapshot"]=snapshot
            if mode=="triage" and any(x["phase"]=="Failed" for x in snapshot["rows"]):
                out["events"]=await step("k8s.events",source.events(h,snapshot))
            series=await step("prometheus.query",source.prometheus(h))
            out["metrics"]=series
            why=lab.validate(snapshot,series)
            if why:
                out["error"]=why
                return out
        names=series["pods"]
        note=f"仅限 {lab.NS}。本次采样有 {len(names)} 个演练 Pod 的 demo 容器当前为已终止且原因为 OOMKilled。"
        if names:note+="匹配 "+", ".join(names)+"。"
        if mode=="triage" and names:
            # The planner selects a check inside the runbook. It cannot issue commands, choose a URL or change scope.
            choices={"confirm":"Pod OOMKilled 后如何确认终止原因和内存趋势？",
                "trend":"Pod OOMKilled 后如何判断短时突增和持续泄漏？",
                "mitigate":"Pod OOMKilled 首次处置前应核对哪些证据和审批条件？"}
            choice=await step("pi.plan",c.pi_runtime.run_json("intent",
                '你是只读故障分诊员。选下一项核查。缺少内存曲线时优先确认，回答 JSON {"next":"confirm"}，允许 confirm、trend、mitigate。',
                json.dumps([dict(reason=p["reason"],code=p["exit"]) for p in snapshot["rows"]]),timeout_seconds=30))
            pick=choice.get("next") if isinstance(choice,dict) else None
            out["planner"]=pick if isinstance(pick,str) and pick in choices else "fallback"
            q=choices.get(out["planner"],choices["confirm"])
            out["question"]=q
            chunks=await step("runbook.hybrid",c.retrieval_agent.retrieve([q],["service_k8s"],top_k=5))
            chunks=await expand_documents(c.store,chunks,q)
            chunks=[x for x in chunks if "oomkilled" in x["doc_title"].lower()]
            if not chunks:
                out["error"]="没有可核验的 OOM 手册"
                return out
            a=await step("pi.answer",c.strategy_evaluator.answer.generate(q,chunks))
            verdict=await step("pi.verify",c.strategy_evaluator.verifier.verify(q,a,chunks))
            out["guide"]=dict(generation=a.generation,answer=a.content,valid=verdict.passed,
                issues=verdict.issues,manual=chunks[0]["doc_title"],version=chunks[0]["version"],source=chunks[0]["content"])
            if not verdict.passed:
                out["error"]="手册引用未通过"
                return out
            note+="终止原因已经核实。没有历史工作集曲线，无法据此认定内存泄漏。"
        if lab.validate(snapshot,series):
            out["error"]="回答完成前采样已过期"
            return out
        out.update(checked=True,answer=note,count=len(names))
    except Exception as e:
        out["error"]="演练数据不可用，请检查本地集群和只读凭据。"+type(e).__name__
    finally:
        out["elapsed_ms"]=round(1000*(time.perf_counter()-start))
    return out

@router.post("/inspect")
async def inspect(body:Inspect,request:Request,user:dict=Depends(require_user)):
    scope(user)
    c=request.app.state.container
    async with gate:
        res=await investigate(c,body.mode)
        await c.store.upsert("v2_observations",res)
        if res["checked"]:
            await c.session_store.redis.set("lab:v2:last:"+user["id"],res["_id"],ex=120)
        return res

@router.post("/search")
async def search(body:Search,request:Request,user:dict=Depends(require_user)):
    c=request.app.state.container
    if user.get("service_domain_id"): raise HTTPException(403,"实验语料需要工程师或全局管理员身份")
    if not body.query.strip():raise HTTPException(400,"请输入问题")
    async with gate:
        a=getattr(request.app.state,"v2_arena",None)
        if a is None:
            a=Arena(c.embeddings,c.pi_runtime)
            await a.build()
            request.app.state.v2_arena=a
        result=await a.run(body.query.strip())
        result["cards"]={uid:a.docs[uid]["content"] for uid in {u for order in result["orders"].values() for u in order[:5]}}
        return result
