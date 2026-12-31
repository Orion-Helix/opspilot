"""OpsPilot seed data: service domains, glossary, maintenance calendar, rules/hooks/skills.

Usage: python -m scripts.seed_data
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from app.config import get_settings
from app.deps import build_container
from app.loop.default_skills import seed_default_skills

SERVICE_DOMAINS = [
    {"_id": "service_k8s", "name": "Kubernetes Platform", "name_en": "Kubernetes Platform", "category": "compute"},
    {"_id": "service_db", "name": "Database Platform", "name_en": "Database Platform", "category": "database"},
    {"_id": "service_network", "name": "Network & Gateway", "name_en": "Network & Gateway", "category": "network"},
    {"_id": "service_storage", "name": "Storage Platform", "name_en": "Storage Platform", "category": "storage"},
    {"_id": "service_release", "name": "Release & Change", "name_en": "Release & Change", "category": "change"},
    {"_id": "service_app", "name": "Application Services", "name_en": "Application Services", "category": "application"},
    {"_id": "service_security", "name": "Security & IAM", "name_en": "Security & IAM", "category": "security"},
]

GLOSSARY = [
    {"canonical": "OOMKilled", "synonyms": ["OOM", "out of memory", "内存溢出", "容器被杀"]},
    {"canonical": "CrashLoopBackOff", "synonyms": ["crash loop", "容器反复重启", "启动失败"]},
    {"canonical": "connection pool", "synonyms": ["连接池", "pool exhausted", "连接耗尽"]},
    {"canonical": "HTTP 502", "synonyms": ["502", "Bad Gateway", "网关错误"]},
    {"canonical": "change window", "synonyms": ["维护窗口", "变更窗口", "发布窗口", "freeze window"]},
    {"canonical": "runbook", "synonyms": ["SOP", "排障手册", "运维手册", "故障处理流程"]},
]

MAINTENANCE_CALENDAR = {
    "timezone": "Asia/Shanghai",
    "regular_change_window": "周二/周四 22:00-24:00",
    "monthly_maintenance_window": "每月最后一个周六 00:00-04:00",
    "release_freeze": "法定节假日前 24 小时起冻结高风险生产变更",
    "emergency_change": "P1/P0 事故可走紧急变更流程，但必须保留审批与回滚记录",
}


async def main() -> None:
    settings = get_settings()
    container = build_container(settings)
    if container.mongo is not None:
        await container.mongo.connect()
    if hasattr(container.session_store, "connect"):
        try:
            await container.session_store.connect()
        except Exception:
            pass

    now = datetime.now(timezone.utc).isoformat()
    store = container.store

    for domain in SERVICE_DOMAINS:
        d = dict(domain)
        d.setdefault("admin_users", [])
        d.setdefault("agent_config", {"model": "deepseek-v4-flash", "temperature": 0.1, "max_tokens": 2048})
        d.setdefault("loop_phase", "human_in_loop")
        d.setdefault("review_stats", {"total": 0, "correct": 0, "accuracy": 0.0})
        d.setdefault("created_at", now)
        d["updated_at"] = now
        await store.upsert_service_domain(d)
        print(f"[service-domain] {d['_id']} {d['name']}")

    for i, g in enumerate(GLOSSARY):
        entry = {
            "_id": f"glossary_seed_{i}",
            "canonical": g["canonical"],
            "synonyms": g["synonyms"],
            "service_domain_id": "",
            "created_by": "seed",
            "created_at": now,
        }
        await store.upsert_glossary(entry)
    print(f"[glossary] {len(GLOSSARY)} entries")

    await container.global_memory.set_maintenance_calendar(MAINTENANCE_CALENDAR)
    print("[maintenance-calendar] seeded")

    await container.rule_engine.seed_defaults()
    await container.hook_engine.seed_defaults()
    created_skills = await seed_default_skills(store)
    print(f"[rules/hooks/skills] baseline ready; new skills={created_skills}")

    if container.mongo is not None:
        await container.mongo.close()


if __name__ == "__main__":
    asyncio.run(main())
