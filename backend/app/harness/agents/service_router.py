"""Service Router: route an incident/query to one or more operational service domains."""
from __future__ import annotations
from typing import Any
from app.llm.client import ChatMessage, LLMClient
from app.storage.store import DataStore
from app.utils.logging import get_logger
logger=get_logger(__name__)

SERVICE_KEYWORDS:dict[str,list[str]]={
    "service_k8s":["kubernetes","k8s","pod","deployment","statefulset","crashloopbackoff","oomkilled","容器","节点","调度"],
    "service_db":["mysql","postgres","redis","数据库","连接池","连接超时","too many connections","慢查询","主从"],
    "service_network":["502","504","gateway","nginx","ingress","dns","网络","丢包","超时","域名","网关"],
    "service_storage":["存储","磁盘","volume","pvc","对象存储","s3","容量","iops","挂载"],
    "service_release":["发布","变更","回滚","维护窗口","freeze","上线","灰度","审批","change"],
    "service_app":["应用","接口","api","服务异常","5xx","线程池","java","python service","业务服务"],
    "service_security":["iam","权限","鉴权","token","证书","credential","密钥","安全","rbac","登录失败"],
}
ROUTE_PROMPT='''你是工程运维服务域路由助手。判断问题最应由哪个服务域处理，仅输出 JSON：\n{{"services":["service_domain_id"],"confidence":0.0,"reason":"简短理由"}}\n候选服务域：{service_domains}\n问题：{query}'''

class ServiceRouter:
    def __init__(self,llm:LLMClient,store:DataStore)->None: self.llm=llm; self.store=store
    async def route(self,query:str)->dict[str,Any]:
        domains=await self.store.list_service_domains(); names={d["_id"]:d.get("name",d["_id"]) for d in domains}; valid=set(names)
        matched,reasons=self._keyword_match(query,valid)
        if matched: return self._result(matched,"keyword",min(0.95,0.65+0.08*len(matched)),reasons,names)
        try:
            desc=", ".join(f"{d['_id']}({d.get('name','')})" for d in domains) or "service_all(通用)"
            data=await self.llm.complete_json([ChatMessage.system("你是工程运维服务域路由助手。"),ChatMessage.user(ROUTE_PROMPT.format(service_domains=desc,query=query))],temperature=0.0)
            services=[d for d in (data.get("services") or []) if d in valid]
            if services:return self._result(services,"llm",float(data.get("confidence",0.7)),[data.get("reason","")],names)
        except Exception as exc: logger.warning("服务域路由 LLM 失败(%s)，回退全域检索",exc)
        return self._result([],"all",0.3,["未匹配特定服务域，使用全域 Runbook 检索"],names)
    @staticmethod
    def _keyword_match(query:str,valid:set[str])->tuple[list[str],list[str]]:
        q=query.lower(); matched=[]; reasons=[]
        for service,kws in SERVICE_KEYWORDS.items():
            if service not in valid: continue
            hits=[k for k in kws if k.lower() in q]
            if hits: matched.append(service); reasons.append(f"命中关键词「{hits[0]}」")
        return matched,reasons
    @staticmethod
    def _result(service_domain_ids:list[str],matched_by:str,confidence:float,reasons:list[str],service_names:dict[str,str])->dict[str,Any]:
        return {"service_domain_ids":service_domain_ids,"service_names":[service_names.get(d,d) for d in service_domain_ids],"matched_by":matched_by,"confidence":round(float(confidence),2),"reasons":reasons}
