"""Real GPU evaluation. Refuses to mutate the interview data store."""
from pathlib import Path
import os,sys,json,re,time,subprocess
from datetime import datetime,timezone
import httpx,redis,pymongo
BACKEND=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BACKEND))
import full
full.config(True)
assert os.environ["MONGODB_DB"]=="opspilot_qa"
db=pymongo.MongoClient(os.environ["MONGODB_URI"],serverSelectionTimeoutMS=4000).opspilot_qa
cache=redis.Redis.from_url(os.environ["REDIS_ADDR"],db=12,decode_responses=True)
h=httpx.Client(base_url="http://127.0.0.1:8781",trust_env=False,timeout=150)
out=BACKEND/"evaluation"
def api(path,method="GET",expected=200,**kw):
    r=h.request(method,"/api/v1/"+path,**kw)
    assert r.status_code==expected,(path,r.status_code,r.text[:280])
    if expected!=200: return expected
    assert r.json()["code"]==0, r.text[:200]
    return r.json()["data"]
def post(path,**data):
    return api(path,"POST",json=data)
def login(name="engineer"):
    row=post("auth/login",username=name,password=name+"123")
    h.headers["Authorization"]="Bearer "+row["token"]
    return row
def status():
    return h.get("/demo/status").raise_for_status().json()
def save(file,data):
    (out/file).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding="utf-8")
def evaluate():
    login()
    cases=json.loads((out/"real_document_qa.json").read_text(encoding="utf8"))
    cases.append(dict(id="pm-502",query="复盘 PM-502-01 中，支付网关 502 的历史原因是什么？",
        service_domain_id="service_network",relevant_files=["payment-502.md"]))
    report={"started":datetime.now(timezone.utc).isoformat(),"samples":[],
        "gpu":subprocess.check_output(["nvidia-smi","--query-gpu=name,driver_version,memory.total","--format=csv,noheader"],text=True).strip(),
        "database":{"mongo":db.command("ping")["ok"],"redis":cache.ping(),
            "vector_dim":len(db.vector_embeddings.find_one()["vector"])}}
    for case in cases:
        t=time.perf_counter()
        a=post("chat",query=case["query"])
        took=round(time.perf_counter()-t,2)
        tr=db.traces.find_one({"_id":a["trace_id"]})
        assert tr and tr["diagnostics"]["timings"]==a["timings"] and len(a["timings"])==6
        assert list(a["runtime"])==["route","intent","rewrite","retrieve","answer","verify"]
        assert cache.ttl("session:"+a["session_id"])>0
        assert api("chat/"+a["session_id"]+"/history")[-1]["meta"]["trace_id"]==a["trace_id"]
        citations=a["citations"]
        docs=[db.documents.find_one({"_id":c["doc_id"]}) for c in citations]
        refs=[int(n) for n in re.findall(r"\[来源(\d+)\]",a["answer"])]
        valid=bool(refs) and all(0<n<=len(docs) for n in refs) and a["verification"]["passed"]
        valid=valid and all(d["status"]=="active" and d["version"] in c["section_path"] and d["service_domain_id"]==c["service_domain_id"] for d,c in zip(docs,citations))
        ranked=a["runtime"].get("retrieve",{}).get("candidates",[])
        target=db.documents.find_one({"source.file_name":case["relevant_files"][0]})["_id"]
        rank=next((r["final_rank"] for r in ranked if r["doc_id"]==target),None)
        row=dict(id=case["id"],query=case["query"],expected_domain=case["service_domain_id"],domains=a["domains"],
              domain_hit=bool(docs) and all(d["service_domain_id"]==case["service_domain_id"] for d in docs),
              expected_cited=valid and any(docs[n-1]["_id"]==target for n in refs),
              rank=rank,seconds=took,citations_valid=valid,documents=[d["title"] for d in docs],
              timings_ms=a["timings"],**{k:a[k] for k in ("answer","trace_id","runtime","generation","verification","fallback_reason","requires_review")})
        report["samples"].append(row)
        print(case["id"],took,row["generation"],rank,valid,row["answer"][:150],flush=True)
        save("gpu-interview.json",report)
    rows=report["samples"]
    report["status"]=status()
    report["summary"]={k:sum(r[k] for r in rows) for k in ("domain_hit","citations_valid","expected_cited")}
    report["summary"].update(n=len(rows),recall_at_5=sum(0<(r["rank"] or 99)<=5 for r in rows)/len(rows),
        mrr=sum(1/r["rank"] if r["rank"] else 0 for r in rows)/len(rows),
        generated=sum(r["generation"] in ("glm4:9b","opspilot-glm4:9b-8k") for r in rows),
        semantic_checked=sum(r["runtime"]["verify"]["engine"]=="pi" for r in rows),
        pi_reranked=sum(r["runtime"]["retrieve"]["engine"]=="pi" for r in rows),
        single_candidate=sum(r["runtime"]["retrieve"]["engine"]=="single" for r in rows))
    print(report["summary"],flush=True)
    save("gpu-interview.json",report)
    assert report["status"]["available"] and report["database"]["vector_dim"]==1024
    assert all(r["expected_cited"] and r["domain_hit"] and r["generation"] in ("glm4:9b","opspilot-glm4:9b-8k") and r["rank"]<=5
               and r["domains"]==[r["expected_domain"]] for r in rows)
if __name__=="__main__":
    evaluate()
