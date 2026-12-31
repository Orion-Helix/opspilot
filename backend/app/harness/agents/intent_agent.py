"""Intent Agent: incident intent, service-domain routing hint and key entities."""
from __future__ import annotations
from app.harness.base import Intent
from app.llm.client import ChatMessage, LLMClient
from app.storage.store import DataStore
from app.utils.logging import get_logger
from app.integrations.pi_runtime import PiAgentRuntimeClient
logger=get_logger(__name__)

INTENT_PROMPT='''你是工程运维故障分诊意图识别助手。仅输出 JSON：
{{
  "type":"incident_triage|runbook_lookup|change_window_query|postmortem_lookup|chitchat|other",
  "services":["service_domain_id"],
  "user_role":"engineer|operator|admin",
  "entities":{{"service":"","error_code":"","environment":"","matter":""}},
  "needs_cross_service":false,
  "confidence":0.0
}}
候选服务域：{service_domains}
用户上下文：{profile}
问题：{query}
'''

class IntentAgent:
    def __init__(self,llm:LLMClient,store:DataStore,pi_runtime:PiAgentRuntimeClient|None=None,timeout:float=1.0)->None:
        self.llm=llm; self.store=store; self.pi_runtime=pi_runtime; self.timeout=timeout
    async def infer(self,query:str,user_id:str="",memory_context:str="")->Intent:
        domains=await self.store.list_service_domains(); desc=", ".join(f"{d['_id']}({d.get('name','')})" for d in domains) or "service_all(通用)"
        profile=await self.store.get_user_profile(user_id) or {}; profile_text=memory_context or str(profile)[:500]
        try:
            prompt=INTENT_PROMPT.format(service_domains=desc,profile=profile_text[:2000],query=query); data=None
            if self.pi_runtime is not None:data=await self.pi_runtime.run_json("intent","你是严谨的工程运维故障分诊意图识别助手。",prompt,timeout_seconds=self.timeout)
            if not isinstance(data,dict):data=await self.llm.complete_json([ChatMessage.system("你是严谨的工程运维故障分诊意图识别助手。"),ChatMessage.user(prompt)],temperature=0.0)
            intent=Intent.from_dict(data)
        except Exception as exc:
            logger.warning("意图识别 LLM 失败(%s)，使用关键词回退",exc); intent=self._keyword_fallback(query)
        valid={d["_id"] for d in domains}
        if not intent.services or (len(intent.services)==1 and intent.services[0]=="service_all"):intent.services=sorted(valid) if valid else ["service_all"]
        intent.services=[d for d in intent.services if d in valid or d=="service_all"] or ["service_all"]
        intent.raw={**(intent.raw or {}),"query":query}
        return intent
    @staticmethod
    def _keyword_fallback(query:str)->Intent:
        q=query.lower(); mapping={
            "service_k8s":["pod","k8s","kubernetes","oomkilled","crashloop"],
            "service_db":["mysql","postgres","数据库","连接池","connection"],
            "service_network":["502","504","dns","nginx","ingress","网关","网络"],
            "service_release":["发布","变更","维护窗口","freeze","回滚"],
            "service_security":["权限","鉴权","token","证书","iam"],
        }
        services=[sid for sid,kws in mapping.items() if any(k in q for k in kws)]
        if any(k in q for k in ["什么时候发布","维护窗口","变更窗口","freeze"]): typ="change_window_query"
        elif any(k in q for k in ["复盘","postmortem","历史事故"]): typ="postmortem_lookup"
        elif any(k in q for k in ["怎么处理","报错","异常","故障","失败","超时","oom","502","crash"]): typ="incident_triage"
        else: typ="runbook_lookup"
        return Intent(type=typ,services=services or ["service_all"],user_role="engineer",needs_cross_service=len(services)>1,confidence=0.55,raw={"query":query})
