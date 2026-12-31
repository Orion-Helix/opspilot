"""Only the project-owned namespace through a bound, short-lived viewer identity."""
import base64,ssl,time,re,json
from pathlib import Path
from datetime import datetime,timezone
import httpx
NS="opspilot-lab"
CREDS=Path(__file__).resolve().parents[3]/"data/lab-viewer.json"
PREFIX="/api/v1/namespaces/"+NS
SELECT='kube_pod_container_status_terminated_reason{namespace="opspilot-lab",container="demo",reason="OOMKilled"} == 1'
UP='up{job="lab-pods"}'
PROM=PREFIX+"/services/http:lab-prom:9090/proxy/api/v1/query"

def now():
    return datetime.now(timezone.utc).isoformat()

def client():
    cfg=json.loads(CREDS.read_text("utf8"))
    if time.time()>cfg["expires"] or not re.fullmatch(r"https://127\.0\.0\.1:\d+",cfg["server"]):
        raise ValueError("lab credential expired or not local")
    tls=ssl.create_default_context(cadata=base64.b64decode(cfg["ca"]).decode())
    return httpx.AsyncClient(base_url=cfg["server"],trust_env=False,verify=tls,timeout=6,follow_redirects=False,
        headers={"Authorization":"Bearer "+cfg["token"]})

def pod_summary(doc):
    rows=[]
    for p in doc["items"]:
        meta,s=p["metadata"],p.get("status",{})
        if meta.get("namespace")!=NS or meta.get("labels",{}).get("app")!="opspilot-drill":continue
        st=next((x for x in s.get("containerStatuses",[]) if x["name"]=="demo"),{})
        state=st.get("state",{})
        term=state.get("terminated") or {}
        rows.append(dict(name=meta["name"],uid=meta["uid"],phase=s.get("phase","Unknown"),
            reason=term.get("reason") or ("Running" if "running" in state else "Unknown"),
            exit=term.get("exitCode"),finished=term.get("finishedAt"),restart=st.get("restartCount"),
            limit=p["spec"]["containers"][0]["resources"]["limits"]["memory"]))
    return sorted(rows,key=lambda x:x["name"])

async def pods(h):
    r=await h.get(PREFIX+"/pods",params={"labelSelector":"app=opspilot-drill"})
    doc=r.raise_for_status().json()
    return {"time":now(),"version":doc["metadata"]["resourceVersion"],"rows":pod_summary(doc)}

async def events(h,snapshot):
    ids={x["uid"] for x in snapshot["rows"]}
    result=(await h.get(PREFIX+"/events")).raise_for_status().json()
    return [dict(pod=x["involvedObject"]["name"],reason=x.get("reason"),at=x["metadata"]["creationTimestamp"])
        for x in result["items"] if x.get("involvedObject",{}).get("uid") in ids][-16:]

async def prometheus(h):
    async def get(expr):
        q=(await h.get(PROM,params={"query":expr})).raise_for_status().json()
        if q.get("status")!="success":raise ValueError("metrics unavailable")
        return q["data"]["result"]
    alive=await get(UP)
    timestamps=await get("timestamp("+UP+")")
    targets=await get(SELECT)
    allrows=await get('kube_pod_info{namespace="opspilot-lab"}')
    return dict(up=bool(alive and alive[0]["value"][1]=="1"),scrape=float(timestamps[0]["value"][1]) if timestamps else 0,
        query=SELECT,observed=now(),pods=sorted([x["metric"]["pod"] for x in targets]),
        uids={r["metric"]["pod"]:r["metric"].get("uid") for r in allrows})

def validate(snap,series):
    rows=snap["rows"]
    if not rows or any(p["reason"]=="Unknown" for p in rows):return "实验容器尚未就绪"
    if not series["up"] or not -3<=time.time()-series["scrape"]<30:return "采样过期或采集目标离线"
    if any(series["uids"].get(x["name"])!=x["uid"] for x in rows):return "两侧 Pod 标识不一致"
    if sorted(p["name"] for p in rows if p["reason"]=="OOMKilled")!=series["pods"]:return "终止原因与指标不一致"
    return ""
