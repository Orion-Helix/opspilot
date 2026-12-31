"""Independent HTTP + RBAC + storage verification. Failure probes use copies of a real response."""
from verify_gpu import h,db,cache,login,status,post,out,json,datetime,timezone
import asyncio,sys,time,copy
from app.integrations import lab_reader as reader
from app.harness import telemetry
dest=out/"v2"
def run():
    tag=datetime.now().strftime("%Y%m%d-%H%M%S")
    report={"time":datetime.now(timezone.utc).isoformat(),"complete":False}
    def save():
        (dest/("lab-"+tag+".json")).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    def call(mode,code=200):
        r=h.post("/demo/v2/inspect",json={"mode":mode})
        assert r.status_code==code,r.status_code
        if code!=200: return code
        result=r.json()
        report[mode]=result
        save()
        stored=db.v2_observations.find_one({"_id":result["_id"]})
        assert stored==result and not stored["executed"]
        assert result["checked"] and result["count"]==1 and result["metrics"]["pods"]==["checkout-oom"],result.get("error")
        assert {x["name"]:x["reason"] for x in result["snapshot"]["rows"]}=={"checkout-oom":"OOMKilled","invoice-error":"Error","catalog-ready":"Running"}
        return result
    report["anonymous"]=call("count",401)
    other=post("auth/login",username="db_owner",password="admin123")
    h.headers["Authorization"]="Bearer "+other["token"]
    report["other_domain"]=call("count",403)
    uid=login()["user"]["id"]
    report["unrecognized_mode"]=call("delete",422)
    report["before"]=status()
    count=call("count")
    assert cache.get("lab:v2:last:"+uid)==count["_id"]
    print("PASS scope + K8s + metrics + Redis + Mongo")
    errors={}
    for name in ["stale","mismatch","missing_uid","offline"]:
        m=copy.deepcopy(count["metrics"])
        if name=="stale":m["scrape"]-=90
        if name=="mismatch":m["pods"]=[]
        if name=="missing_uid":m["uids"]={}
        if name=="offline":m["up"]=False
        errors[name]=reader.validate(count["snapshot"],m)
        assert errors[name]
    report["injected"]=errors
    report["guards"]=[]
    for x in json.loads((dest/"baseline.json").read_text("utf8"))["guard"]:
        report["guards"].append(dict(**x,after=telemetry.needs_live_data(x["query"])))
    save()
    a=call("triage")
    assert a["planner"]!="fallback" and a["guide"]["valid"] and a["guide"]["generation"] in ("glm4:9b","opspilot-glm4:9b-8k"),a.get("guide",{}).get("generation")
    assert any(x["tool"]=="k8s.events" for x in a["steps"])
    print("PASS plan",a["planner"],a["guide"]["manual"],a["guide"]["generation"])
    r=h.post("/demo/v2/search",json={"query":"上一次支付入口报坏网关的复盘结论"}).raise_for_status().json()
    report["search"]=r
    save()
    assert len(r["orders"]["selective"])==10
    print("search",r["orders"]["selective"][0])
    report["chat"]=[]
    for q in ["线上还有 Pod 在报 OOM 吗？","生产环境的 MySQL 连接池满了吗？","现在还有 Pod 处于 OOMKilled 吗？",
          "我们生产集群当前有多少个 Pod 处于 OOMKilled 状态？请只给出实时数量。","当前普通生产变更的时间窗口是多少？",
          "Pod 被 OOMKilled 后首先应该核对哪些证据？"]:
        ans=post("chat",query=q)
        report["chat"].append(dict(query=q,**{k:ans[k] for k in ("trace_id","generation","answer","verification","evidence_gap","domains")}))
        save()
        if len(report["chat"])<=4:assert ans["generation"]=="abstain" and not ans["citations"]
        else:assert ans["verification"]["passed"] and ans["citations"] and not ans.get("evidence_gap")
        print("chat",ans["generation"],ans["answer"][:45])
    report["after"]=status()
    report["complete"]=True
    save()
    print("PASS",tag)
if __name__=="__main__":run()
