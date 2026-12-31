"""Local-only V17 desk trial. The browser sees the redacted derivative, never the raw files."""
import json
import os
import sys
import subprocess
from time import perf_counter
from tempfile import TemporaryDirectory
from hashlib import sha256
from pathlib import Path
import httpx
from .inputs import HERE,ROOT,OUT,WORK,SOURCES,require,read
os.environ.update(OPSPILOT_DESK_VERSION="17",OPSPILOT_TRIAL_READONLY="1",CUDA_VISIBLE_DEVICES="-1")
sys.path.insert(0,str(HERE.parent/"v12"))
from v12.check import server


def snapshot():
    files=list(OUT.glob("*.json"))+[WORK/f for f in SOURCES if (WORK/f).exists()]
    return {f:sha256(f.read_bytes()).hexdigest() for f in files}


def probe(url):
    with httpx.Client(base_url=url,trust_env=False,timeout=15) as c:
        path="/demo/v17/evidence"
        def login(user,password):
            res=c.post("/api/v1/auth/login",json=dict(username=user,password=password)).raise_for_status()
            c.headers["Authorization"]="Bearer "+res.json()["data"]["token"]
        info=c.get("/demo/status").raise_for_status().json()
        require(info["trial_readonly"] and info["cpu"] and info["version"]=="17.0","wrong profile")
        require(c.get(path).status_code==401,"login")
        login("k8s_owner","admin123")
        require(c.get(path).status_code==403,"domain")
        login("engineer","engineer123")
        expected={k:read(k+".json") for k in ("reconciliation","clock","reviews")}
        reads=[]
        for _ in range(30):
            start=perf_counter()
            r=c.get(path).raise_for_status()
            data=r.json()
            reads.append((perf_counter()-start)*1000)
            require(r.headers["cache-control"]=="no-store" and data==expected,"drift")
        login("admin","admin123")
        require(c.get(path).status_code==200,"admin")
        blocked=[]
        for method,target in [(m,path) for m in ("POST","PUT","PATCH","DELETE")]+[
                ("POST","/demo/v17/approve"),("POST","/demo/v17/retry"),("GET","/demo/v17/raw"),
                ("GET","/openapi.json"),("GET","/docs"),("GET","/api/v1/sessions"),
                ("POST","/demo/v15/diagnose"),("GET","/demo/v16/catalog"),("POST","/api/v1/feedback")]:
            require(c.request(method,target).status_code==403,"mutation or uncontrolled route")
            blocked.append(method+" "+target)
        return dict(reads=len(reads),per_read=len(expected["reconciliation"]["items"]),
                    rejected=blocked,guest=401,restricted=403,p95_ms=round(sorted(reads)[28],3))


def main():
    shots=WORK/"shots"
    shots.mkdir(exist_ok=True,parents=True)
    before=snapshot()
    with TemporaryDirectory(dir=WORK) as d:
        with server(Path(d)) as (port,seconds):
            url=f"http://127.0.0.1:{port}"
            result=probe(url)
            print("API OK",flush=True)
            browser=json.loads(subprocess.check_output(["node","web/scripts/v17-check.mjs",url],
                cwd=ROOT,env=dict(os.environ,OPSPILOT_QA_SHOTS=str(shots)),timeout=110))
    require(snapshot()==before,"inputs changed")
    doc=dict(http=result,ready_seconds=seconds,browser=browser,files_unchanged=len(before),shutdown=True)
    (WORK/"trial.json").write_text(json.dumps(doc,indent=2),encoding="utf8")
    print(doc)


if __name__=="__main__":
    main()
