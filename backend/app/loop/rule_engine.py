"""Rule Engine: deterministic production guardrails for OpsPilot."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Optional
from app.storage.store import DataStore

DEFAULT_RULES = [
    {"_id":"rule_cite_source","name":"cite_source_rule","scope":"global","content":"所有关键诊断结论必须附带 active Runbook / SOP 来源引用。","priority":100,"status":"active","auto_generated":False,"confidence":1.0,"created_by":"system","created_at":""},
    {"_id":"rule_no_guess","name":"no_guess_rule","scope":"global","content":"现有 active Runbook 中没有明确依据时必须说明证据不足，不得依据模型记忆补全操作步骤。","priority":100,"status":"active","auto_generated":False,"confidence":1.0,"created_by":"system","created_at":""},
    {"_id":"rule_no_autonomous_destructive_action","name":"destructive_action_guardrail","scope":"global","content":"重启生产服务、删除 Pod、kill session、修改生产配置等破坏性操作只能作为建议，并明确标记人工确认与回滚前置条件。","priority":110,"status":"active","auto_generated":False,"confidence":1.0,"created_by":"system","created_at":""},
]

class RuleEngine:
    def __init__(self, store: DataStore) -> None: self.store = store
    async def seed_defaults(self) -> None:
        now=datetime.now(timezone.utc).isoformat()
        for rule in DEFAULT_RULES:
            r=dict(rule); r["created_at"]=r["created_at"] or now
            if await self.store.get("rules", r["_id"]) is None: await self.store.upsert_rule(r)
    async def active_rules(self, service_domain_ids: Optional[list[str]] = None) -> list[dict[str, Any]]:
        rules=await self.store.list_rules(status="active")
        if service_domain_ids:
            allowed=set(service_domain_ids)
            rules=[r for r in rules if r.get("scope")=="global" or (r.get("scope")=="service_domain" and r.get("service_domain_id") in allowed)]
        else: rules=[r for r in rules if r.get("scope")=="global"]
        rules.sort(key=lambda r:r.get("priority",0), reverse=True); return rules
    def format_rules(self, rules:list[dict[str,Any]])->str:
        return "\n".join(f"- {r.get('content','')}" for r in rules) if rules else "- 必须引用 active Runbook\n- 证据不足不猜测\n- 破坏性操作必须人工确认"
    async def register(self, rule:dict[str,Any], auto_activate:bool=False)->None:
        rule["status"]="active" if auto_activate else rule.get("status","pending"); rule.setdefault("auto_generated",True); rule.setdefault("created_at",datetime.now(timezone.utc).isoformat()); await self.store.upsert_rule(rule)
    async def approve(self, rule_id:str)->None:
        rule=await self.store.get("rules",rule_id)
        if rule: rule["status"]="active"; await self.store.upsert_rule(rule)
    async def deprecate(self, rule_id:str)->None:
        rule=await self.store.get("rules",rule_id)
        if rule: rule["status"]="deprecated"; await self.store.upsert_rule(rule)
