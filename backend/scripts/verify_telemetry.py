"""Replay the actual failure on the isolated server. Never rewrite the original fixture."""
import hashlib
import statistics
from verify_gpu import h, out, save, login, post, json, status, time, datetime, timezone, db
from app.harness import telemetry

def run():
    fixture=out/"live-count-failure.json"
    original=json.loads(fixture.read_text(encoding="utf8"))
    login()
    report={"original_id":original["_id"],"original_sha256":hashlib.sha256(fixture.read_bytes()).hexdigest(),
            "time":datetime.now(timezone.utc).isoformat(),"blocked":[],"guidance":[],"regression":[]}
    def store_row(key,query,a,elapsed):
        trace=db.traces.find_one({"_id":a["trace_id"]})
        assert trace["answer"]==a["answer"] and len(trace["diagnostics"]["timings"])==6
        report[key].append({"query":query,"seconds":elapsed,"documents":[x["doc_title"] for x in a["citations"]],
            **{k:a[k] for k in ("generation","domains","verification","answer","trace_id","evidence_gap")},
            "fallback_reason":a["fallback_reason"],"engine":{k:v["engine"] for k,v in a["runtime"].items()}})
        save("live-count-retest.json",report)
        print(key,a["generation"],query[:42],a["answer"][:64],flush=True)
    before=status()["services"]["pi_calls"].get("answer",0)
    previous=""
    for i,q in enumerate([original["query"],"那现在有几个？","线上 MySQL 当前连接数是多少？",
            "目前生产集群有几台节点故障？","How many pods are OOMKilled right now?","列出现在异常的 Pod"]):
        t=time.perf_counter()
        if i==0:
            lines=h.post("/demo/diagnose",json=dict(query=q)).raise_for_status().text.splitlines()
            events=[json.loads(x) for x in lines]
            assert not events[0]["retrieval"]["citations"]
            a=events[-1]["result"]
            previous=a["session_id"]
        else:
            a=post("chat",query=q,session_id=previous if i==1 else None)
        store_row("blocked",q,a,round(time.perf_counter()-t,2))
        assert not a["citations"] and not a["verification"]["passed"] and not a["skills"]
        assert a["generation"]=="abstain" and a["evidence_gap"]==telemetry.GAP and a["answer"]==telemetry.MESSAGE
        assert db.feedback.find_one({"detail.trace_id":a["trace_id"],"signal":"verifier_fail"})
    report["answer_calls_for_live_queries"]=status()["services"]["pi_calls"].get("answer",0)-before
    assert report["answer_calls_for_live_queries"]==0
    for q in ["如何查看当前 OOMKilled 的 Pod 数量？","Pod OOMKilled 缓解后手册要求至少观察多久？",
              "我们看到 3 个 Pod 报 OOMKilled，应该先核对哪些证据？"]:
        t=time.perf_counter()
        a=post("chat",query=q)
        store_row("guidance",q,a,round(time.perf_counter()-t,2))
        assert not a["evidence_gap"] and a["retrieved_count"]>0
        assert not telemetry.unsupported_observation(a["answer"])
        assert not telemetry.unsupported_tool(a["answer"],"\n".join(c["snippet"] for c in a["citations"]))
        if "至少观察" in q:
            assert "15" in a["answer"] and a["verification"]["passed"] and a["generation"] in ("glm4:9b","opspilot-glm4:9b-8k")
    samples=json.loads((out/"gpu-interview.json").read_text(encoding="utf8"))["samples"]
    assert len(samples)==11
    for x in samples:
        t=time.perf_counter()
        a=post("chat",query=x["query"])
        store_row("regression",x["query"],a,round(time.perf_counter()-t,2))
        assert a["verification"]["passed"] and a["generation"] in ("glm4:9b","opspilot-glm4:9b-8k") and not a["evidence_gap"]
        assert a["domains"]==[x["expected_domain"]]
        assert set(x["documents"])=={c["doc_title"] for c in a["citations"]}
    report["median_regression_seconds"]=statistics.median(x["seconds"] for x in report["regression"])
    report["status"]=status()
    assert report["status"]["available"]
    report["complete"]=True
    save("live-count-retest.json",report)
    print("PASS",len(report["blocked"]),"live questions,",len(report["guidance"]),"guidance questions,",len(report["regression"]),"fixed cases")
if __name__=="__main__":
    run()
