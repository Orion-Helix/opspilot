"""Global memory: cross-service shared rules, maintenance calendar and glossary context."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any
from app.storage.store import DataStore

def _now()->str: return datetime.now(timezone.utc).isoformat()

class GlobalMemory:
    def __init__(self, store:DataStore)->None: self.store=store
    async def get(self)->dict[str,Any]:
        mem=await self.store.get("global_memory","global")
        if mem is None: mem={"_id":"global","maintenance_calendar":{},"global_rules":[],"created_at":_now()}
        return mem
    async def set_maintenance_calendar(self, calendar:dict[str,Any])->None:
        mem=await self.get(); mem["maintenance_calendar"]=calendar; await self.store.upsert("global_memory",mem)
        await self.store.upsert("org_memory_items",{
            "_id":"orgmem_global_maintenance_calendar","scope":"global","service_domain_id":"",
            "type":"maintenance_calendar","title":"Current Maintenance / Change Calendar","content":str(calendar),
            "source_refs":[],"source_doc_ids":[],"authority":"admin_approved","confidence":1.0,
            "review_status":"approved","status":"active","access_scope":["engineer","operator","admin"],
            "revision":1,"updated_at":datetime.now(timezone.utc),
        })
    async def get_maintenance_calendar(self)->dict[str,Any]:
        item=await self.store.get("org_memory_items","orgmem_global_maintenance_calendar")
        mem=await self.get()
        if item and item.get("status")=="active": return mem.get("maintenance_calendar",{})
        return mem.get("maintenance_calendar",{})
    async def add_global_rule(self, rule:str)->None:
        mem=await self.get(); mem.setdefault("global_rules",[]).append(rule); await self.store.upsert("global_memory",mem)
