"""管理接口：Skills / Loop / Glossary / 审核中心 / 仪表盘 / 服务域子 Agent 可视化。

除登录/问答外，管理侧接口均要求管理员权限（Bearer Token）。
服务负责人（service_domain_id 非空）只能看到本服务域数据；系统管理员（service_domain_id 空）看全部。
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.deps import require_admin, scope_service_domain
from app.api.schemas import ApiResponse, GlossaryCreate, LoopPhaseUpdate, ReviewSubmit
from app.utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/admin", tags=["admin"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _scoped(items: list[dict[str, Any]], scope: Optional[str], service_field: str = "service_domain_id", include_global: bool = False) -> list[dict[str, Any]]:
    """按管理员可见范围过滤：scope 为空返回全部；否则仅本服务域（可含全局）。"""
    if not scope:
        return items
    out = []
    for it in items:
        if it.get(service_field) == scope:
            out.append(it)
        elif include_global and it.get("scope") == "global":
            out.append(it)
    return out


def _check_scope(owner_service: str, scope: Optional[str]) -> None:
    """校验资源是否属于当前管理员的服务域范围。"""
    if scope and owner_service != scope:
        raise HTTPException(status_code=403, detail="无权访问其它服务域的数据")


# ==================== 仪表盘（Loop 全景） ====================
@router.get("/dashboard", response_model=ApiResponse)
async def dashboard(request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    store = container.store
    settings = container.settings
    scope = scope_service_domain(user)

    service_domains = _scoped(await store.list_service_domains(), scope, service_field="_id")
    docs = _scoped(await store.list_documents(), scope)
    chunks = _scoped(await store.list_all_chunks(), scope)
    skills = _scoped(await store.list_skills(), scope, include_global=True)
    hooks = _scoped(await store.list_hooks(), scope, include_global=True)
    rules = _scoped(await store.list_rules(), scope, include_global=True)
    traces = await store.list_recent_traces(limit=300)
    if scope:
        traces = [t for t in traces if scope in (t.get("intent") or {}).get("services", [])]
    feedback = await container.feedback_collector.stats(scope)
    pending_reviews = _scoped(await store.list_review_orders(status="pending"), scope)
    test_questions = _scoped(await store.list_test_questions(), scope)
    relations = await store.list_relations()
    if scope:
        relations = [r for r in relations if r.get("from_service_domain") == scope or r.get("to_service_domain") == scope]

    service_rows = []
    for d in service_domains:
        did = d.get("_id", "")
        stats = d.get("review_stats") or {"total": 0, "correct": 0, "accuracy": 0.0}
        service_rows.append(
            {
                "_id": did,
                "name": d.get("name", did),
                "name_en": d.get("name_en", ""),
                "category": d.get("category", ""),
                "admin_users": d.get("admin_users", []),
                "agent_config": d.get("agent_config", {}),
                "loop_phase": d.get("loop_phase", "human_in_loop"),
                "review_stats": stats,
                "fade_out": d.get("fade_out"),
                "doc_count": sum(1 for x in docs if x.get("service_domain_id") == did),
                "chunk_count": sum(1 for x in chunks if x.get("service_domain_id") == did),
                "skill_count": sum(1 for s in skills if s.get("service_domain_id") == did or s.get("scope") == "global"),
                "conflict_count": sum(
                    1 for r in relations if r.get("relation_type") == "conflict"
                    and (r.get("from_service_domain") == did or r.get("to_service_domain") == did)
                ),
            }
        )

    return ApiResponse(
        data={
            "loop_phase_global": settings.loop_phase,
            "loop_enabled": settings.loop_enabled,
            "thresholds": {
                "accuracy": settings.review_accuracy_threshold,
                "min_samples": settings.review_min_samples,
                "high_confidence": settings.hook_high_confidence,
                "skill_min_cluster": settings.skill_min_cluster,
                "skill_sandbox_min_success": settings.skill_sandbox_min_success,
            },
            "service_domains": service_rows,
            "skills": skills,
            "hooks": hooks,
            "rules": rules,
            "feedback": feedback,
            "trace_count": len(traces),
            "pending_review_count": len(pending_reviews),
            "test_question_count": len(test_questions),
        }
    )


# ==================== 服务域子 Agent 可视化 ====================
@router.get("/agents", response_model=ApiResponse)
async def agents(request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    store = container.store
    scope = scope_service_domain(user)

    service_domains = _scoped(await store.list_service_domains(), scope, service_field="_id")
    docs = _scoped(await store.list_documents(), scope)
    skills = _scoped(await store.list_skills(), scope)
    hooks = _scoped(await store.list_hooks(), scope, include_global=True)

    rows = []
    for d in service_domains:
        did = d.get("_id", "")
        topic_rows = await store.find("memory_topics", {"service_domain_id": did})
        topic_counts: dict[str, int] = {}
        for topic in topic_rows:
            key = topic.get("topic_key", "other")
            topic_counts[key] = topic_counts.get(key, 0) + int(topic.get("count", 0))
        hot = sorted(topic_counts.items(), key=lambda kv: kv[1], reverse=True)[:5]
        config = d.get("agent_config") or {}
        rows.append(
            {
                "_id": did,
                "name": d.get("name", did),
                "name_en": d.get("name_en", ""),
                "agent_config": config,
                "model": config.get("model", container.settings.deepseek_model),
                "temperature": config.get("temperature", container.settings.deepseek_temperature),
                "loop_phase": d.get("loop_phase", "human_in_loop"),
                "review_stats": d.get("review_stats") or {"total": 0, "correct": 0, "accuracy": 0.0},
                "doc_count": sum(1 for x in docs if x.get("service_domain_id") == did),
                "skill_count": sum(1 for s in skills if s.get("service_domain_id") == did),
                "hook_count": sum(1 for h in hooks if h.get("service_domain_id") == did or h.get("scope") == "global"),
                "hot_queries": [{"q": q, "n": c} for q, c in hot],
                "replicas": 1 if config.get("replicas") is None else config.get("replicas"),
            }
        )
    return ApiResponse(data=rows)


# ==================== 审核中心 ====================
@router.get("/review/orders", response_model=ApiResponse)
async def list_review_orders(
    request: Request,
    service_domain_id: Optional[str] = None,
    status: Optional[str] = None,
    user: dict = Depends(require_admin),
):
    container = request.app.state.container
    scope = scope_service_domain(user)
    if scope:
        service_domain_id = scope  # 服务负责人只能看本服务域审核单
    return ApiResponse(data=await container.store.list_review_orders(service_domain_id=service_domain_id, status=status))


@router.get("/review/orders/{order_id}", response_model=ApiResponse)
async def get_review_order(order_id: str, request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    order = await container.store.get_review_order(order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="审核单不存在")
    _check_scope(order.get("service_domain_id", ""), scope_service_domain(user))
    return ApiResponse(data=order)


@router.post("/review/orders/{order_id}/submit", response_model=ApiResponse)
async def submit_review(order_id: str, body: ReviewSubmit, request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    order = await container.store.get_review_order(order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="审核单不存在")
    _check_scope(order.get("service_domain_id", ""), scope_service_domain(user))
    try:
        order = await container.review_engine.submit_review(
            order_id, [v.model_dump() for v in body.verdicts], user["id"]
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ApiResponse(data=order)


@router.get("/review/stats", response_model=ApiResponse)
async def review_stats(request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    store = container.store
    scope = scope_service_domain(user)
    service_domains = _scoped(await store.list_service_domains(), scope, service_field="_id")
    rows = []
    for d in service_domains:
        did = d.get("_id", "")
        stats = d.get("review_stats") or {"total": 0, "correct": 0, "accuracy": 0.0}
        rows.append(
            {
                "service_domain_id": did,
                "name": d.get("name", did),
                "loop_phase": d.get("loop_phase", "human_in_loop"),
                "stats": stats,
                "fade_out": d.get("fade_out"),
                "threshold": container.settings.review_accuracy_threshold,
                "min_samples": container.settings.review_min_samples,
            }
        )
    return ApiResponse(data=rows)


# ==================== 为文档（重新）生成审核单 ====================
@router.post("/documents/{doc_id}/review", response_model=ApiResponse)
async def generate_review(doc_id: str, request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    doc = await container.store.get_document(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    _check_scope(doc.get("service_domain_id", ""), scope_service_domain(user))
    order = await container.review_engine.create_review_order(doc)
    return ApiResponse(data=order)


# ==================== Loop 观测 ====================
@router.get("/feedback/pending", response_model=ApiResponse)
async def pending_feedback(request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    scope = scope_service_domain(user)
    pending = await container.feedback_collector.pending()
    if scope:
        pending = [p for p in pending if (p.get("detail") or {}).get("service_domain_id") == scope]
    return ApiResponse(data=pending)


@router.get("/traces", response_model=ApiResponse)
async def list_traces(request: Request, limit: int = 50, user: dict = Depends(require_admin)):
    container = request.app.state.container
    scope = scope_service_domain(user)
    traces = await container.store.list_recent_traces(limit=limit)
    if scope:
        traces = [t for t in traces if scope in (t.get("intent") or {}).get("services", [])]
    return ApiResponse(data=traces)


@router.post("/loop/phase", response_model=ApiResponse)
async def set_loop_phase(body: LoopPhaseUpdate, request: Request, user: dict = Depends(require_admin)):
    """设置全局 Loop 阶段（仅影响 Skills/Hooks/Rules 的自动生效阈值）。

    注意：各服务域的人工审核阶段（loop_phase）由累计正确率与样本量独立驱动，
    不受此全局开关影响，避免误把未达标服务域推进到"人在环外"。仅系统管理员可调用。
    """
    if scope_service_domain(user):
        raise HTTPException(status_code=403, detail="仅系统管理员可设置全局阶段")
    container = request.app.state.container
    if container.settings.full_stack and body.phase!="human_in_loop":
        raise HTTPException(409,"本地全栈版的策略发布需要人工审核")
    if body.phase not in ("human_in_loop", "human_on_loop", "human_out_of_loop"):
        raise HTTPException(status_code=400, detail="非法阶段")
    container.settings.loop_phase = body.phase
    return ApiResponse(data={"loop_phase": body.phase})


# ==================== Skills / Hooks / Rules / Glossary ====================
@router.get("/skills", response_model=ApiResponse)
async def list_skills(request: Request, status: Optional[str] = None, user: dict = Depends(require_admin)):
    container = request.app.state.container
    skills = await container.store.list_skills(status=status)
    return ApiResponse(data=_scoped(skills, scope_service_domain(user), include_global=True))


@router.post("/skills/{skill_id}/approve", response_model=ApiResponse)
async def approve_skill(skill_id: str, request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    if container.settings.full_stack:
        from app.loop.release import transition
        return ApiResponse(data=await transition(container,skill_id,"approve",user,scope_service_domain(user)))
    skill = await container.store.get_skill(skill_id)
    if skill is None:
        return ApiResponse(code=1, message="Skill 不存在")
    scope = scope_service_domain(user)
    if scope and skill.get("service_domain_id") != scope:
        raise HTTPException(status_code=403, detail="无权审核其它服务域的 Skill")
    skill["status"] = "active"
    await container.store.upsert_skill(skill)
    return ApiResponse(data=skill)


@router.post("/skills/{skill_id}/{operation}", response_model=ApiResponse)
async def change_release(skill_id: str, operation: str, request: Request, user: dict = Depends(require_admin)):
    from app.loop.release import transition
    c=request.app.state.container
    if operation not in ("promote","rollback","reject") or not c.settings.full_stack:
        raise HTTPException(404,"操作不存在")
    return ApiResponse(data=await transition(c,skill_id,operation,user,scope_service_domain(user)))


@router.get("/releases", response_model=ApiResponse)
async def releases(request: Request, user: dict = Depends(require_admin)):
    from app.loop.release import stats
    c=request.app.state.container
    scope=scope_service_domain(user)
    skills=_scoped(await c.store.list_skills(),scope)
    result=[]
    for skill in sorted(skills,key=lambda s:s.get("created_at",""),reverse=True):
        if skill.get("experiment_id"):
            exp=await c.store.get("experiments",skill["experiment_id"])
            if exp:
                result.append({"skill":skill,"state":exp["status"],"stats":exp.get("canary_stats") or await stats(c.store,exp)})
    reviews=await c.store.find("action_reviews",{"status":"pending"})
    reviews=[r for r in reviews if not scope or r["domains"]==[scope]]
    return ApiResponse(data={"experiments":result,"minimum":c.settings.loop_rollback_min_samples,
        "reviews":sorted(reviews,key=lambda r:r["created_at"],reverse=True)})


@router.post("/actions/{trace_id}/{decision}",response_model=ApiResponse)
async def review_action(trace_id: str,decision: str,request: Request,user: dict = Depends(require_admin)):
    from app.loop.release import release_lock
    store=request.app.state.container.store
    scope=scope_service_domain(user)
    async with release_lock:
        row=await store.get("action_reviews",trace_id)
        if not row or decision not in ("confirm","reject"):
            raise HTTPException(404,"审核记录不存在")
        if scope and row["domains"]!=[scope]:
            raise HTTPException(403,"超出服务域")
        if row["status"]!="pending":
            raise HTTPException(409,"该记录已审阅")
        row.update(status="confirmed" if decision=="confirm" else "rejected",
                   reviewed_by=user["id"],reviewed_at=_now(),executed=False)
        await store.upsert("action_reviews",row)
        return ApiResponse(data=row)


@router.post("/loop/run", response_model=ApiResponse)
async def run_loop(request: Request, user: dict = Depends(require_admin)):
    if scope_service_domain(user):
        raise HTTPException(status_code=403, detail="仅系统管理员可触发全局 Loop")
    container = request.app.state.container
    job = await container.job_queue.enqueue("run_loop", {"requested_by": user["id"]})
    return ApiResponse(data={
        "queued": True, "job_id": job["_id"], "status": job["status"],
        "message": "Loop 已进入异步队列，页面将持续跟踪五阶段执行结果",
    })


@router.get("/loop/jobs/{job_id}", response_model=ApiResponse)
async def get_loop_job(job_id: str, request: Request, user: dict = Depends(require_admin)):
    if scope_service_domain(user):
        raise HTTPException(status_code=403, detail="仅系统管理员可查看全局 Loop 作业")
    job = await request.app.state.container.store.get("async_jobs", job_id)
    if not job or job.get("type") != "run_loop":
        raise HTTPException(status_code=404, detail="Loop 作业不存在")
    return ApiResponse(data=job)


@router.get("/loop/jobs", response_model=ApiResponse)
async def list_loop_jobs(request: Request, limit: int = 10, user: dict = Depends(require_admin)):
    if scope_service_domain(user):
        raise HTTPException(status_code=403, detail="仅系统管理员可查看全局 Loop 作业")
    jobs = await request.app.state.container.store.find("async_jobs", {"type": "run_loop"})
    jobs.sort(key=lambda row: str(row.get("created_at", "")), reverse=True)
    return ApiResponse(data=jobs[: max(1, min(limit, 50))])


@router.get("/loop/stats", response_model=ApiResponse)
async def loop_stats(request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    return ApiResponse(data=await container.loop_engine.stats())


@router.get("/system-insights", response_model=ApiResponse)
async def system_insights(request: Request, user: dict = Depends(require_admin)):
    """聚合记忆、事实与进化平面，只返回管理看板所需的统计和非敏感元数据。"""
    container = request.app.state.container
    store = container.store
    scope = scope_service_domain(user)

    docs = _scoped(await store.list_documents(), scope)
    chunks = _scoped(await store.list_all_chunks(), scope)
    relations = await store.list_relations()
    if scope:
        relations = [r for r in relations if r.get("from_service_domain") == scope or r.get("to_service_domain") == scope]

    traces = await store.list_recent_traces(limit=500)
    if scope:
        traces = [t for t in traces if scope in (t.get("intent") or {}).get("services", [])]
    session_ids = {t.get("session_id") for t in traces if t.get("session_id")}
    events = await store.find("conversation_events")
    summaries = await store.find("conversation_summaries")
    if scope:
        events = [e for e in events if e.get("session_id") in session_ids]
        summaries = [s for s in summaries if s.get("session_id") in session_ids]

    user_items = await store.find("user_memory_items")
    candidates = await store.find("memory_candidates")
    org_items = await store.find("org_memory_items")
    topics = await store.find("memory_topics")
    usage = await store.find("memory_usage")
    if scope:
        # 服务负责人只看本服务域/全局组织记忆，不暴露用户长期记忆统计。
        user_items = []
        candidates = []
        org_items = [m for m in org_items if m.get("scope") == "global" or m.get("service_domain_id") == scope]
        topics = [m for m in topics if m.get("service_domain_id") == scope]
        usage = [m for m in usage if m.get("session_id") in session_ids]

    skills = _scoped(await store.list_skills(), scope, include_global=True)
    hooks = _scoped(await store.list_hooks(), scope, include_global=True)
    rules = _scoped(await store.list_rules(), scope, include_global=True)
    artifact_ids = {x.get("_id") for x in skills + hooks + rules}
    experiments = [x for x in await store.find("experiments") if not scope or x.get("artifact_id") in artifact_ids]
    executions = [x for x in await store.find("strategy_executions") if not scope or x.get("artifact_id") in artifact_ids]
    versions = [x for x in await store.find("strategy_versions") if not scope or x.get("artifact_id") in artifact_ids]
    proposals = await store.find("strategy_proposals")
    if scope:
        proposals = [p for p in proposals if any(skill_id in artifact_ids for skill_id in p.get("skill_ids", []))]

    feedback = await store.find("feedback")
    if scope:
        trace_ids = {t.get("_id") for t in traces}
        feedback = [f for f in feedback if f.get("trace_id") in trace_ids or (f.get("detail") or {}).get("service_domain_id") == scope]

    def count_status(rows: list[dict[str, Any]], status: str) -> int:
        return sum(1 for row in rows if row.get("status") == status)

    return ApiResponse(data={
        "memory_planes": [
            {"key": "working", "name": "工作记忆", "count": len(session_ids), "detail": f"{len(session_ids)} 个活跃/可追溯会话", "store": "Redis · TTL"},
            {"key": "episodic", "name": "情景记忆", "count": len(events), "detail": f"{len(events)} 个事件 / {len(summaries)} 个摘要", "store": "MongoDB · Append-only"},
            {"key": "user", "name": "用户语义记忆", "count": count_status(user_items, "active"), "detail": f"{len(candidates)} 个待确认候选" if not scope else "服务域视角不展示用户隐私", "store": "MongoDB · Consent"},
            {"key": "organization", "name": "组织知识记忆", "count": count_status(org_items, "active"), "detail": f"{len(org_items)} 条带来源知识", "store": "MongoDB · Source-bound"},
            {"key": "learning", "name": "程序性学习记忆", "count": len(skills) + len(hooks) + len(rules), "detail": f"{len(skills)} Skills · {len(hooks)} Hooks · {len(rules)} Rules", "store": "Versioned Policy"},
        ],
        "fact_plane": {
            "documents": len(docs), "active_documents": count_status(docs, "active"),
            "chunks": len(chunks), "relations": len(relations),
            "conflicts": sum(1 for r in relations if r.get("relation_type") == "conflict"),
        },
        "governance": {
            "usage_records": len(usage),
            "stale_org_memory": count_status(org_items, "stale"),
            "pending_candidates": count_status(candidates, "pending"),
        },
        "evolution": {
            "strategy_versions": len(versions), "executions": len(executions),
            "experiments": experiments, "proposals": proposals[:20],
            "treatment": sum(1 for x in executions if x.get("group") == "treatment"),
            "control": sum(1 for x in executions if x.get("group") == "control"),
        },
        "signals": {
            key: sum(1 for row in feedback if row.get("signal") == key)
            for key in ("up", "down", "correction", "copy", "follow_up", "abandon", "verifier_pass", "verifier_fail")
        },
        "recent_traces": [
            {"id": t.get("_id"), "query": t.get("query", ""), "latency_ms": t.get("latency_ms", 0),
             "success": t.get("success", False), "intent": (t.get("intent") or {}).get("type", ""),
             "created_at": str(t.get("created_at", ""))}
            for t in traces[:12]
        ],
    })


@router.get("/glossary", response_model=ApiResponse)
async def list_glossary(request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    return ApiResponse(data=await container.store.list_glossary())


@router.post("/glossary", response_model=ApiResponse)
async def create_glossary(body: GlossaryCreate, request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    entry = {
        "_id": "glossary_" + uuid.uuid4().hex,
        "canonical": body.canonical,
        "synonyms": body.synonyms,
        "service_domain_id": body.service_domain_id,
        "created_by": "admin",
        "created_at": _now(),
    }
    await container.store.upsert_glossary(entry)
    return ApiResponse(data=entry)


@router.get("/hooks", response_model=ApiResponse)
async def list_hooks(request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    return ApiResponse(data=_scoped(await container.store.list_hooks(), scope_service_domain(user), include_global=True))


@router.get("/rules", response_model=ApiResponse)
async def list_rules(request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    return ApiResponse(data=_scoped(await container.store.list_rules(), scope_service_domain(user), include_global=True))
