"""Harness shared types for OpsPilot."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any

INTENT_TYPES=("incident_triage","runbook_lookup","change_window_query","postmortem_lookup","chitchat","other")

@dataclass
class Intent:
    type:str="other"
    services:list[str]=field(default_factory=list)
    user_role:str="engineer"
    entities:dict[str,Any]=field(default_factory=dict)
    needs_cross_service:bool=False
    confidence:float=0.5
    raw:dict[str,Any]=field(default_factory=dict)
    @classmethod
    def from_dict(cls,data:dict[str,Any])->"Intent":
        if not isinstance(data,dict): return cls()
        t=data.get("type","other"); t=t if t in INTENT_TYPES else "other"
        return cls(type=t,services=[str(d) for d in (data.get("services") or [])],user_role=str(data.get("user_role","engineer")),entities=data.get("entities") or {},needs_cross_service=bool(data.get("needs_cross_service",False)),confidence=float(data.get("confidence",0.5)),raw=data)

@dataclass
class Citation:
    doc_id:str=""; doc_title:str=""; service_domain_id:str=""; chunk_index:int=0; section_path:list[str]=field(default_factory=list); snippet:str=""
    def to_dict(self)->dict[str,Any]: return {"doc_id":self.doc_id,"doc_title":self.doc_title,"service_domain_id":self.service_domain_id,"chunk_index":self.chunk_index,"section_path":self.section_path,"snippet":self.snippet}

@dataclass
class Answer:
    generation: str = field(default="", kw_only=True)
    evidence_gap: str = field(default="", kw_only=True)
    fallback_reason: str = field(default="", kw_only=True)
    content:str=""; citations:list[Citation]=field(default_factory=list); service_domain_ids:list[str]=field(default_factory=list); confidence:float=0.5; verification:dict[str,Any]=field(default_factory=dict)
    def to_dict(self)->dict[str,Any]: return {"content":self.content,"citations":[c.to_dict() for c in self.citations],"service_domain_ids":self.service_domain_ids,"confidence":self.confidence,"verification":self.verification}

@dataclass
class VerificationResult:
    passed:bool=True; score:float=1.0; issues:list[str]=field(default_factory=list)
    @classmethod
    def from_dict(cls,data:dict[str,Any])->"VerificationResult":
        if not isinstance(data,dict): return cls()
        return cls(passed=bool(data.get("passed",data.get("pass",True))),score=float(data.get("score",1.0)),issues=[str(i) for i in (data.get("issues") or [])])
    def to_dict(self)->dict[str,Any]: return {"passed":self.passed,"score":self.score,"issues":self.issues}
