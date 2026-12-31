"""A reviewable extractive candidate. It can only attach a matching, active source sentence."""
from dataclasses import replace
import re
from app.loop.paired import omissions
TEXT="Do not infer OOM only from a restart count."
def supplement(query,answer,chunks,skills):
    enabled=any(s.get("evidence_rule")=="oom_restart_v21" and s.get("service_domain_id")=="service_k8s" for s in skills)
    if not enabled or "OOM" not in query or answer.generation not in ("glm4:9b","opspilot-glm4:9b-8k") or "restart" not in omissions(answer.content):
        return answer
    if not re.search(r"凭|次数|证据|确认|核实|排查|核查|初诊|诊断|定位|还原|查证|检查|查哪些|判定|判断|核对",query):
        return answer
    for i,chunk in enumerate(chunks,1):
        if (chunk.get("service_domain_id")=="service_k8s" and chunk.get("version")=="2.1"
                and chunk.get("doc_title")=="Kubernetes Pod OOMKilled Runbook"
                and TEXT in chunk["content"] and i<=len(answer.citations)
                and answer.citations[i-1].doc_id==chunk["doc_id"] and TEXT in answer.citations[i-1].snippet):
            return replace(answer,content=answer.content+"\n手册补充 · 不能仅凭重启次数判断 OOM。"+TEXT+f"[来源{i}]")
    return answer

async def confirm(ev,skill,first,progress=None):
    import hashlib,json,time
    from app.harness.base import Intent
    from app.local_demo import expand_documents
    from app.loop.paired import CASES,decision
    if "restart" not in first["selected"]: raise ValueError("No recurring restart omission")
    packed=CASES.with_name("confirmation.json")
    plan=json.loads(packed.read_text("utf8"))
    pairs=[]
    old={r["query"] for r in first["details"]+first["dev"]}
    skill.update(name="OOM · 手册原文补充",trigger={"intent_patterns":["OOM"]},
        action={"type":"workflow","steps":[]},rubric_rules=[],evidence_rule="oom_restart_v21")
    for domain,q,control in [("service_k8s",q,"") for q in plan["test"]]+plan["controls"]:
        if q in old:raise ValueError("not a fresh query")
        old.add(q)
        hits=await ev.retrieval.retrieve([q],[domain],top_k=ev.executor.default_top_k)
        chunks=await expand_documents(ev.retrieval.store,hits,q)
        rules=await ev.rules.active_rules([domain])
        base=await ev.answer.generate(q,chunks,rules=rules,intent=Intent(type="incident_triage",services=[domain]))
        variant=supplement(q,base,chunks,[skill] if domain==skill["service_domain_id"] else [])
        row=dict(query=q,domain=domain,split="control" if control else "test",triggered=variant is not base,
            evidence=[(c["doc_title"],c["version"],hashlib.sha256(c["content"].encode()).hexdigest()) for c in chunks])
        # Isolate the effect of the postprocessor. Identical model output and evidence, shared verdict if unchanged.
        vb=await ev.verifier.verify(q,base,chunks)
        va=await ev.verifier.verify(q,variant,chunks) if variant is not base else vb
        for arm,a,v in [("baseline",base,vb),("candidate",variant,va)]:
            ok=bool(v.passed and a.generation in ("glm4:9b","opspilot-glm4:9b-8k") and a.citations)
            missing=omissions(a.content) if not control else ([] if re.search(control,a.content,re.I) else ["control"])
            res=dict(answer=a.content,missing=missing,issues=v.issues,valid=ok,passed=ok and not missing,
                     generation=a.generation,score=(1-len(missing)/(1 if control else 4)) if ok else 0)
            row.update({arm+"_"+k:v for k,v in res.items()})
        pairs.append(row)
        if progress:progress("pair",row)
    value=decision(pairs,["restart"])
    value.update(protocol="oom-cited-v2",fixture_sha=hashlib.sha256(packed.read_bytes()).hexdigest(),
                 selected=["restart"],counts=first["counts"],dev=first["dev"],rules=[TEXT],
                 control_changes=sum(x["triggered"] for x in pairs if x["split"]=="control"))
    value["passed"]=value["passed"] and not value["control_changes"] and value["losses"]==0
    return value
