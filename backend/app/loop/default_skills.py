"""Built-in executable troubleshooting Skills for OpsPilot.

These are workflow policies, not display-only prompt snippets. They give the
runtime a deterministic baseline before enough incident traces exist for Skill Miner.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.storage.store import DataStore


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


DEFAULT_SKILLS: list[dict[str, Any]] = [
    {
        "_id": "skill_k8s_oom_triage_seed",
        "name": "Kubernetes OOM Triage",
        "description": "针对 OOMKilled/内存异常扩大证据召回，并按事件→资源→趋势→处置顺序组织排障建议。",
        "service_domain_id": "service_k8s", "scope": "service_domain",
        "trigger": {
            "intent_patterns": ["OOMKilled", "OOM", "内存溢出", "容器被杀", "memory limit"],
            "entities_required": ["service"], "confidence_threshold": 0.75,
        },
        "action": {
            "type": "workflow",
            "steps": [
                {"step": 1, "action": "extract_entity", "params": {"entity": "service"}},
                {"step": 2, "action": "retrieve", "params": {"query": "{service} OOMKilled event request limit working set memory leak", "top_k": 8}},
                {"step": 3, "action": "generate", "params": {"template": "现象-证据-判断-处置-回滚"}},
            ],
        },
        "unique_rules": ["不得把‘直接提高内存 limit’作为默认第一步；必须先核对事件、request/limit 与内存趋势。"],
        "rubric_rules": ["关键处置建议必须引用 active Runbook；存在潜在破坏性操作时只给出人工确认后的建议。"],
    },
    {
        "_id": "skill_db_connection_triage_seed",
        "name": "Database Connection Triage",
        "description": "对数据库连接超时、连接池耗尽与连接数异常执行可重复的诊断工作流。",
        "service_domain_id": "service_db", "scope": "service_domain",
        "trigger": {
            "intent_patterns": ["连接超时", "连接池", "too many connections", "connection refused", "连接耗尽"],
            "entities_required": ["service"], "confidence_threshold": 0.72,
        },
        "action": {
            "type": "workflow",
            "steps": [
                {"step": 1, "action": "extract_entity", "params": {"entity": "service"}},
                {"step": 2, "action": "retrieve", "params": {"query": "{service} database connection timeout pool exhausted max_connections active sessions", "top_k": 8}},
                {"step": 3, "action": "generate", "params": {"template": "范围确认-连接指标-依赖检查-处置-复盘"}},
            ],
        },
        "unique_rules": ["涉及 kill session、重启数据库或修改 max_connections 时必须标记风险并要求人工确认。"],
        "rubric_rules": ["至少区分客户端连接池问题、数据库端连接上限和网络路径三类可能性。"],
    },
    {
        "_id": "skill_change_window_seed",
        "name": "Change Window Verification",
        "description": "对发布、变更、冻结期和维护窗口问题同步检索 active SOP 与维护日历。",
        "service_domain_id": "", "scope": "global",
        "trigger": {
            "intent_patterns": ["发布", "变更", "维护窗口", "freeze", "什么时候上线", "紧急变更"],
            "entities_required": ["matter"], "confidence_threshold": 0.78,
        },
        "action": {
            "type": "workflow",
            "steps": [
                {"step": 1, "action": "retrieve", "params": {"query": "{matter} change window release freeze emergency rollback approval", "top_k": 8}},
                {"step": 2, "action": "call_tool", "params": {"tool": "maintenance_calendar_lookup"}},
                {"step": 3, "action": "generate", "params": {"template": "窗口-前置条件-审批-回滚核验表"}},
            ],
        },
        "unique_rules": ["明确区分常规窗口、冻结期和紧急变更；Runbook 与维护日历冲突时以 active 变更策略并提示人工确认。"],
        "rubric_rules": ["不得把历史 Postmortem 中的临时豁免当作当前发布规则。"],
    },
]


async def seed_default_skills(store: DataStore) -> int:
    created = 0
    for template in DEFAULT_SKILLS:
        if await store.get_skill(template["_id"]) is not None:
            continue
        skill = {
            **template,
            "metrics": {"trigger_count": 0, "success_count": 0, "success_rate": 0.0, "avg_latency_ms": 0, "last_triggered": ""},
            "version": 1, "status": "active", "auto_generated": False,
            "confidence": 1.0, "gray_percent": 1.0, "created_by": "system_seed",
            "origin": "builtin_baseline", "created_at": _now(),
        }
        await store.upsert_skill(skill)
        await store.upsert("strategy_versions", {
            "_id": f"strategy_version_{skill['_id']}_v1_seed",
            "artifact_id": skill["_id"], "artifact_type": "skill", "version": 1,
            "reason": "builtin_baseline_seeded", "snapshot": skill, "created_at": _now(),
        })
        created += 1
    return created
