"""Exercise both manual and adverse-feedback paths on genuine model answers in QA only."""
from verify_controls import api,post,db,cache,login,status,job,uuid,hashlib,save,json,out,time
import sys
FILE="gpu-release.json"
report=json.loads((out/FILE).read_text("utf8")) if (out/FILE).exists() else {}

def send(a,q,signal="correction"):
    return post("feedback",signal=signal,query=q,session_id=a["session_id"],answer=a["answer"],
        detail={"rule":"分点列出原文支持的排查证据，避免无依据的操作。"})["job_id"]

def exercise(auto=False):
    q="MySQL Too many connections 时要同时对比哪些连接指标？" if auto else "Pod 被 OOMKilled 后首先应该核对哪些证据？"
    uid=login()["user"]["id"]
    answer=post("chat",query=q)
    assert answer["generation"] in ("glm4:9b","opspilot-glm4:9b-8k"),answer["answer"][:125]
    tid=answer["trace_id"]
    jid=send(answer,q)
    print("queued",jid,flush=True)
    cycle=job(jid)
    skill=db.skills.find_one({"source_trace":tid})
    assert skill and skill["status"]=="pending" and skill["replay"]["passed"],(str(skill)[:300],cycle["summary"])
    sid=skill["_id"]
    exid=skill["experiment_id"]
    root="admin/skills/"+sid+"/"
    def exp():
        return db.experiments.find_one({"_id":exid})
    assert exp()["status"]=="pending_review"
    assert api(root+"approve","POST",403)==403
    pending=post("chat",query=q)
    assert skill["name"] not in pending["skills"] and not db.strategy_executions.count_documents({"artifact_id":sid})
    print("PASS pending / replay / isolated / engineer 403",flush=True)
    login("admin")
    assert api(root+"promote","POST",409)==409
    post(root+"approve")
    assert exp()["status"]=="running"
    assert api(root+"promote","POST",409)==409
    login()
    results=[]
    record=dict(feedback_job=jid,trace=tid,skill=sid,experiment=exid,
        observed=cycle["signals"],reflect=cycle["reflect"]["root_causes"],adapt=cycle["adaptations"],
        replay=skill["replay"],pending_trace=pending["trace_id"],unauthorized=403,early_publish=409,
        gray=skill["gray_percent"],buckets=results)
    key="negative_feedback" if auto else "manual"
    report[key]=record
    save(FILE,report)
    try:
        for group in ["treatment","control","control","treatment"]:
            while True:
                session=uuid.uuid4().hex
                keystr=f"{uid}:{session}:{sid}:{skill['version']}"
                bucket=int(hashlib.sha256(keystr.encode()).hexdigest()[:8],16)/0xFFFFFFFF
                if (bucket<skill["gray_percent"])==(group=="treatment"): break
            a=post("chat",query=q,session_id=session)
            row=db.strategy_executions.find_one({"trace_id":a["trace_id"],"artifact_id":sid})
            assert row and row["group"]==group and row["success"] and a["generation"] in ("glm4:9b","opspilot-glm4:9b-8k"),str(row)
            assert (skill["name"] in a["skills"])==(group=="treatment")
            assert a["memory"]["procedural"]>0
            results.append(dict(group=group,bucket=row["bucket"],trace=a["trace_id"],triggered=a["skills"],
                  procedural=a["memory"]["procedural"],queries=a["queries"],success=row["success"]))
            save(FILE,report)
            print("PASS",group,row["bucket"],flush=True)
        if auto:
            # One deliberately negative label, confined to the QA acceptance exercise.
            record["deliberate_negative_label"]=a["trace_id"]
            outcome=job(send(a,q,"down"))
            assert outcome["deployed"]["rolled_back"]==1 and exp()["status"]=="rolled_back"
            record["rollback_rates"]={k:exp()[k] for k in ("treatment_success","control_success","sample_count")}
            login("admin")
            for draft in db.skills.find({"source_trace":a["trace_id"],"status":"pending"}):
                post("admin/skills/"+draft["_id"]+"/reject")
        else:
            login("admin")
            published=post(root+"promote")
            assert published["gray_percent"]==1 and exp()["status"]=="published"
            login()
            issued=post("chat",query=q)
            assert skill["name"] in issued["skills"]
            record["published_trace"]=issued["trace_id"]
            login("admin")
            post(root+"rollback")
        assert exp()["status"]=="rolled_back"
        login()
        after=post("chat",query=q)
        assert skill["name"] not in after["skills"] and after["generation"] in ("glm4:9b","opspilot-glm4:9b-8k")
        record["restored_trace"]=after["trace_id"]
        record["rollback"]=db.skills.find_one({"_id":sid})["rollback_reason"]
        record["versions"]=[x["reason"] for x in db.strategy_versions.find({"artifact_id":sid})]
        record["pi_calls"]=status()["services"]["pi_calls"]
        record["stream_entries"]=cache.xlen("opspilot_qa:jobs")
        assert record["stream_entries"]>0 and record["pi_calls"].get("reflect",0)>0
        assert any(v["job_id"]==jid for _,v in cache.xrange("opspilot_qa:jobs"))
        save(FILE,report)
        print("PASS",record["versions"],flush=True)
    finally:
        if exp()["status"] in ("running","published"):
            login("admin")
            post(root+"rollback")
if __name__=="__main__":
    if "auto" not in sys.argv: exercise()
    if "manual" not in sys.argv: exercise(True)
