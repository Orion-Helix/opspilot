"""End-to-end checks against isolated test DBs. Uses the same API as the UI."""
import hashlib
import uuid
from verify_gpu import api,post,login,status,db,cache,save,out,json,time,datetime,timezone
FILE="gpu-controls.json"
report={}
def check(label,**details):
    report[label]=details
    save(FILE,report)
    print("PASS",label,flush=True)

def job(job_id):
    for _ in range(480):
        row=db.async_jobs.find_one({"_id":job_id})
        if row and row["status"] in ("completed","failed"):
            assert row["status"]=="completed",str(row["result"])[:300]
            return row["result"]
        time.sleep(.5)
    raise TimeoutError(job_id)

def memory():
    login()
    assert api("admin/dashboard",expected=403)==403
    assert api("memory/me","POST",400,json=dict(key="answer_style",value="短句",consent=False))==400
    assert api("memory/me","POST",400,json=dict(key="password",value="redacted",consent=True))==400
    login("admin")
    assert len(api("admin/agents"))==7
    doc=db.documents.find_one({"source.file_name":"oomkilled-runbook.md","status":"active"})
    ref=dict(doc_id=doc["_id"],chunk_id=doc["_id"]+":0",document_version=doc["version"])
    base=dict(service_domain_id="service_k8s",title="OOMKilled 核查",content="回查 OOMKilled 手册中 Pod 事件与容器状态。",source_refs=[ref])
    for altered in (dict(service_domain_id="service_db"),dict(source_refs=[dict(ref,document_version="outdated")]),
                    dict(source_refs=[dict(ref,chunk_id="unknown")])):
        assert api("memory/organization","POST",400,json={**base,**altered})==400
    check("scope",engineer_admin_access=403,invalid_source=400,version_mismatch=400,cross_domain=400,
          sensitive_key=400,no_consent=400,domains=7)
    org=post("memory/organization",**base)
    login()
    pref=post("memory/me",key="answer_style",value="中文，分点列出",consent=True)
    try:
        q="OOMKilled 可以把重启 Pod 当成第一步吗？"
        answer=post("chat",query=q)
        tid=answer["trace_id"]
        sid=answer["session_id"]
        used=[row["memory_id"] for row in db.memory_usage.find({"trace_id":tid})]
        assert {pref["_id"],org["_id"]}.issubset(set(used)), (used,answer["memory"])
        assert answer["requires_review"] and answer["memory"]["source_chunks"]>=1
        assert answer["citations"][0]["doc_id"]==doc["_id"] and answer["generation"] in ("glm4:9b","opspilot-glm4:9b-8k")
        assert api("admin/actions/"+tid+"/confirm","POST",403)==403
        assert api("feedback","POST",400,json=dict(query=q,answer="mismatched",session_id=sid,signal="down"))==400
        follow=post("chat",query="那首先要核对哪些证据？",session_id=sid)
        assert follow["route"]["matched_by"]=="context" and follow["memory"]["working"]>=2 and follow["memory"]["episodic"]
        assert follow["generation"] in ("glm4:9b","opspilot-glm4:9b-8k") and follow["domains"]==["service_k8s"],follow["answer"]
        summary=api("memory/sessions/"+sid+"/summary")
        ttl=cache.ttl("session:"+sid)
        n=db.conversation_events.count_documents({"session_id":sid})
        assert n==4 and ttl>0 and summary["summary"]
        check("memory",session_id=sid,trace=tid,redis_ttl=ttl,events=n,user=pref["_id"],organization=org["_id"],
              source=ref,usage=used,initial=answer["memory"],followup=follow["memory"],followup_answer=follow["answer"])
    finally:
        api("memory/me/"+pref["_id"],"DELETE")
        login("admin")
        api("memory/organization/"+org["_id"],"DELETE")
    assert api("chat/"+sid+"/history",expected=404)==404
    assert any(row["_id"]==tid for row in api("admin/releases")["reviews"])
    decision=post("admin/actions/"+tid+"/confirm")
    assert not decision["executed"] and decision["status"]=="confirmed"
    assert api("admin/actions/"+tid+"/reject","POST",409)==409
    check("high_risk",trace=tid,engineer=403,admin=decision["status"],executed=decision["executed"],repeat=409,cross_user_history=404)
    login()
    unknown=post("chat",query="帮我规划下周的旅行")
    assert unknown["generation"]=="abstain" and not unknown["citations"] and not unknown["verification"]["passed"]
    failed=db.feedback.find_one({"detail.trace_id":unknown["trace_id"],"signal":"verifier_fail"})
    assert failed
    check("abstain",trace=unknown["trace_id"],signal=failed["signal"],answer=unknown["answer"])
    locked=post("chat",query="HTTP 502 和 Pod 的网关故障如何排查？",service_domain_ids=["service_network"])
    assert locked["citations"] and all(c["service_domain_id"]=="service_network" for c in locked["citations"])
    check("restricted_domain",trace=locked["trace_id"],domains=locked["domains"])

def upload():
    login("admin")
    tag=uuid.uuid4().hex[:10]
    body="# Verification "+tag+"\n\n## Read-only check\n\nSample "+tag+" only. Inspect PVC storage events and available space before any change."
    result=api("documents/upload","POST",files={"file":(tag+".md",body.encode(),"text/markdown")},data={"service_domain_id":"service_storage"})
    detail=job(result["job_id"])
    review_path="admin/review/orders/"+detail["review_id"]
    questions=api(review_path)["qa_pairs"]
    assert questions and questions[0]["generator"]=="pi",questions[0].get("generator")
    verdicts=[dict(index=i,correct=bool(x["citations"] and tag in x["citations"][0]["snippet"])) for i,x in enumerate(questions)]
    reviewed=post(review_path+"/submit",verdicts=verdicts)
    assert reviewed["status"]!="pending"
    doc=db.documents.find_one({"_id":detail["document_id"]})
    assert doc and doc["status"]=="active" and db.vector_embeddings.count_documents({"doc_id":doc["_id"]})>0
    ref=dict(doc_id=doc["_id"],chunk_id=doc["_id"]+":0",document_version=doc["version"])
    try:
        org=post("memory/organization",service_domain_id="service_storage",title=tag,content="PVC",source_refs=[ref])
    finally:
        post("documents/"+doc["_id"]+"/status",status="archived")
    assert db.org_memory_items.find_one({"_id":org["_id"]})["status"]=="stale"
    assert db.vector_embeddings.count_documents({"doc_id":doc["_id"]})==0
    assert api("memory/organization","POST",400,json=dict(service_domain_id="service_storage",title=tag,content="PVC",source_refs=[ref]))==400
    assert api("documents/jobs/"+result["job_id"])["status"]=="completed"
    check("document",job=result["job_id"],doc=doc["_id"],review=detail.get("review_id"),
          index="active",archived=True,memory="stale",vectors_after_archive=0,archived_ref=400,
          questions=len(questions),generator=questions[0]["generator"],review_status=reviewed["status"])

def persistence():
    saved=json.loads((out/FILE).read_text(encoding="utf-8"))
    login()
    sid=saved["memory"]["session_id"]
    tid=saved["memory"]["trace"]
    assert api("chat/"+sid+"/history")[1]["meta"]["trace_id"]==tid and cache.ttl("session:"+sid)>0
    assert api("memory/sessions/"+sid+"/summary")["summary"]
    report.update(saved)
    check("restart",trace=tid,ttl=cache.ttl("session:"+sid),history=True,summary=True,pi_calls=status()["services"]["pi_calls"])

if __name__=="__main__":
    import sys
    if "restart" in sys.argv:
        persistence()
    else:
        memory()
        upload()
