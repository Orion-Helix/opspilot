"""服务域记忆：服务域级知识（Skills/Hooks/Rules、FAQ、术语表、冲突、热点趋势）。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.storage.store import DataStore


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ServiceDomainMemory:
    def __init__(self, store: DataStore, topic_retention_days: int = 90) -> None:
        self.store = store
        self.topic_retention_days = topic_retention_days

    async def get_service_domain_memory(self, service_domain_id: str) -> dict[str, Any]:
        mem = await self.store.get("service_domain_memory", service_domain_id)
        if mem is None:
            mem = {"_id": service_domain_id, "service_domain_id": service_domain_id, "faqs": [], "hot_queries": {}, "conflicts": [], "created_at": _now()}
        return mem

    async def bump_hot_query(self, service_domain_id: str, query: str) -> None:
        from app.retrieval.bm25 import tokenize

        tokens = [token for token in tokenize(query) if len(token.strip()) > 1]
        topic = tokens[0] if tokens else "other"
        day = datetime.now(timezone.utc).date().isoformat()
        await self.store.increment(
            "memory_topics", f"{service_domain_id}:{day}:{topic}", "count", 1,
            {
                "service_domain_id": service_domain_id, "topic_key": topic, "date": day,
                "created_at": datetime.now(timezone.utc),
                "expires_at": datetime.now(timezone.utc) + timedelta(days=self.topic_retention_days),
            },
        )

    async def add_faq(self, service_domain_id: str, question: str, answer: str, source: str = "loop_engine") -> None:
        raise ValueError("FAQ 必须通过 OrganizationMemory.publish 绑定官方 source_refs")

    async def match_faq(self, service_domain_id: str, query: str) -> Optional[dict[str, Any]]:
        """FAQ 优先匹配（关键词重叠）——回答热点问题直接命中缓存。"""
        return None

    async def record_conflict(self, service_domain_id: str, relation: dict[str, Any]) -> None:
        mem = await self.get_service_domain_memory(service_domain_id)
        mem.setdefault("conflicts", []).append(relation)
        mem["conflicts"] = mem["conflicts"][-100:]
        await self.store.upsert("service_domain_memory", mem)
