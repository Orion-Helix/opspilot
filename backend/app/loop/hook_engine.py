"""Hook Engine: cross-service incident triggers and runtime expansion."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Optional
from app.harness.base import Intent
from app.storage.store import DataStore

DEFAULT_HOOKS = [{
    "_id": "hook_cross_service_incident",
    "name": "cross_service_incident_hook",
    "service_domain_id": "",
    "scope": "global",
    "trigger": {
        "intent_patterns": ["502", "连接超时", "CrashLoopBackOff", "发布失败", "鉴权失败"],
        "keyword_any": ["502", "连接超时", "CrashLoopBackOff", "发布失败", "鉴权失败"],
        "min_services": 1,
    },
    "action": {"type": "cross_service_retrieval", "expand_services": True},
    "confidence": 1.0, "status": "active", "auto_generated": False,
    "created_by": "system", "created_at": "",
}]


class HookEngine:
    def __init__(self, store: DataStore) -> None:
        self.store = store

    async def seed_defaults(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        for hook in DEFAULT_HOOKS:
            h = dict(hook); h["created_at"] = h["created_at"] or now
            if await self.store.get("hooks", h["_id"]) is None:
                await self.store.upsert_hook(h)

    async def active_hooks(self, service_domain_id: Optional[str] = None) -> list[dict[str, Any]]:
        return await self.store.list_hooks(service_domain_id=service_domain_id, status="active")

    def evaluate(self, hooks: list[dict[str, Any]], query: str, intent: Intent) -> list[dict[str, Any]]:
        matched = []
        for hook in hooks:
            trigger = hook.get("trigger", {})
            patterns = trigger.get("intent_patterns", []) + trigger.get("keyword_any", [])
            if patterns and any(p.lower() in query.lower() for p in patterns):
                matched.append(hook)
        return matched

    async def apply(self, hooks: list[dict[str, Any]], intent: Intent, service_domain_ids: list[str]) -> list[str]:
        result = list(service_domain_ids)
        query = intent.raw.get("query", "")
        kw_service = {
            "502": ["service_network", "service_app"],
            "连接超时": ["service_db", "service_network", "service_app"],
            "CrashLoopBackOff": ["service_k8s", "service_app"],
            "发布失败": ["service_release", "service_app", "service_k8s"],
            "鉴权失败": ["service_security", "service_app"],
        }
        for hook in hooks:
            action = hook.get("action", {})
            if action.get("type") == "cross_service_retrieval" or action.get("expand_services"):
                for kw, domains in kw_service.items():
                    if kw.lower() in query.lower():
                        for domain in domains:
                            if domain not in result:
                                result.append(domain)
        return result

    async def register(self, hook: dict[str, Any], auto_activate: bool = False) -> None:
        hook["status"] = "active" if auto_activate else hook.get("status", "pending")
        hook.setdefault("auto_generated", True)
        hook.setdefault("created_at", datetime.now(timezone.utc).isoformat())
        await self.store.upsert_hook(hook)

    async def approve(self, hook_id: str) -> None:
        hook = await self.store.get("hooks", hook_id)
        if hook:
            hook["status"] = "active"
            await self.store.upsert_hook(hook)
