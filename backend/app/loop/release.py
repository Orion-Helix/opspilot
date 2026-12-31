"""Guarded single-instance promotion and rollback for the local deployment."""
import asyncio
import uuid
from datetime import datetime,timezone
from fastapi import HTTPException
from app.local_demo import TERMS
from app.harness import telemetry

release_lock=asyncio.Lock()

def now():
    return datetime.now(timezone.utc).isoformat()


async def from_feedback(engine,cases,reflection):
    """Only matched trace IDs can turn into reviewable candidates. No user-supplied code or tool."""
    store=engine.store
    created=[]
    for item in cases:
        if item["signal"] not in ("down","correction","verifier_fail"):
            continue
        detail=item.get("detail") or {}
        tid=detail.get("trace_id")
        if not tid or await store.find("skills",{"source_trace":tid}):
            continue
        trace=await store.get("traces",tid)
        if not trace or trace["user_id"]!=item["user_id"] or trace["query"]!=item["query"]:
            continue
        if ((trace.get("diagnostics") or {}).get("evidence_gap") or telemetry.needs_live_data(trace["query"])
                or telemetry.unsupported_observation(trace.get("answer",""))):
            continue
        domains=trace["intent"].get("services",[])
        if len(domains)!=1 or not trace.get("retrieved_chunks"):
            continue
        domain=domains[0]
        query=trace["query"]
        key=next((x for x in TERMS if x in query.lower()),None)
        phrase=query[query.lower().index(key):query.lower().index(key)+len(key)] if key else query
        expansion=TERMS.get(key,trace["retrieved_chunks"][0]["doc_title"])
        proposal=str(detail.get("rule") or "").strip()[:200]
        if not proposal:
            proposal="先列出手册要求的核查证据，区分故障定位与需要批准的处置。"
        skill={"_id":"skill_"+uuid.uuid4().hex,"source_trace":tid,"source_signal":item["signal"],
            "scope":"service_domain","service_domain_id":domain,"name":phrase+" · 证据核查",
            "trigger":{"intent_patterns":[phrase]},"action":{"type":"workflow","steps":[
                {"action":"retrieve","params":{"query":"{matter} "+expansion,"top_k":7}}]},
            "rubric_rules":[proposal],"reflection":reflection.get("root_causes",{}),
            "metrics":{"trigger_count":0,"success_rate":0.0},"status":"pending","version":1,
            "gray_percent":engine.settings.loop_gray_percent,"experiment_id":"exp_"+uuid.uuid4().hex,
            "auto_generated":True,"created_by":"loop_engine","created_at":now()}
        if (domain=="service_k8s" and "OOM" in query and engine.settings.full_stack
                and not detail.get("rule") and item["signal"]=="down"):
            from app.loop.paired import evaluate
            replay=await evaluate(engine.strategy_evaluator,skill)
            if not replay["passed"] and "restart" in replay["selected"]:
                from app.loop.evidence_skill import confirm
                skill["prior_replay"]=replay
                replay=await confirm(engine.strategy_evaluator,skill,replay)
        else:
            replay=await engine.strategy_evaluator.replay_skill(skill,[trace])
        skill["replay"]=replay
        await engine.skill_miner.register(skill,auto_activate=False)
        await engine._snapshot_strategy(skill,"candidate_created")
        await store.upsert("experiments",{"_id":skill["experiment_id"],"artifact_id":skill["_id"],
            "artifact_type":"skill","version":1,"gray_percent":skill["gray_percent"],"replay":replay,
            "status":"pending_review" if replay["passed"] else "replay_failed","created_at":now()})
        created.append({"type":"skill","id":skill["_id"],"name":skill["name"],"auto_activated":False,
                        "replayed":replay["passed"]})
    return created


async def stats(store,experiment):
    rows=await store.find("strategy_executions",{"experiment_id":experiment["_id"]})
    result={}
    for group in ("treatment","control"):
        completed=[r for r in rows if r["group"]==group and r.get("success") is not None]
        result[group]=len(completed)
        result[group+"_success"]=sum(bool(r["success"]) for r in completed)/max(1,len(completed))
    return result


async def transition(c,skill_id,operation,user,scope):
    async with release_lock:
        skill=await c.store.get_skill(skill_id)
        if not skill:
            raise HTTPException(404,"技能不存在")
        if scope and scope!=skill.get("service_domain_id"):
            raise HTTPException(403,"无权审核该服务域")
        exp=await c.store.get("experiments",skill.get("experiment_id",""))
        if not exp or exp["artifact_id"]!=skill_id:
            raise HTTPException(409,"缺少对应实验")
        state=exp["status"]
        if operation=="approve" and state=="pending_review" and skill["status"]=="pending":
            if not skill.get("replay",{}).get("passed") or not exp["replay"].get("passed"):
                raise HTTPException(409,"回放未通过")
            for other in await c.store.list_skills(status="active"):
                if other.get("service_domain_id")==skill["service_domain_id"] and other.get("trigger")==skill.get("trigger"):
                    raise HTTPException(409,"同触发条件已有生效技能，请先回滚")
            skill.update(status="active",approved_by=user["id"])
            exp.update(status="running")
        elif operation=="promote" and state=="running":
            metrics=await stats(c.store,exp)
            if min(metrics["treatment"],metrics["control"])<c.settings.loop_rollback_min_samples:
                raise HTTPException(409,"两组样本尚不足")
            if metrics["treatment_success"]<=0 or metrics["treatment_success"]<metrics["control_success"]:
                raise HTTPException(409,"灰度组效果未达到基线")
            skill.update(gray_percent=1.0)
            exp.update(status="published",gray_percent=1.0,canary_stats=metrics)
        elif operation=="rollback" and state in ("running","published"):
            skill.update(status="deprecated",gray_percent=0.0,rollback_reason="manual")
            exp.update(status="rolled_back",gray_percent=0.0)
        elif operation=="reject" and state in ("pending_review","replay_failed"):
            skill.update(status="deprecated",gray_percent=0.0)
            exp.update(status="rejected",gray_percent=0.0)
        else:
            raise HTTPException(409,"当前状态不允许此操作")
        skill.update(updated_at=now(),reviewed_by=user["id"])
        exp.update(updated_at=now(),reviewed_by=user["id"])
        await c.store.upsert("experiments",exp)
        await c.store.upsert_skill(skill)
        await c.loop_engine._snapshot_strategy(skill,operation)
        return skill
