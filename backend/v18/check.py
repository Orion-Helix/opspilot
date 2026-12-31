"""Full local acceptance on an isolated loopback instance."""
import csv
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx

from .core import ROOT, SOURCE, WORK, LIMIT, PINS, workspace, select
from .samples import examples
from v17.inputs import SOURCES, WORK as RAW, require

os.environ.update(OPSPILOT_DESK_VERSION="18", OPSPILOT_TRIAL_READONLY="1", CUDA_VISIBLE_DEVICES="-1")
sys.path.insert(0, str(ROOT/"backend/v12"))
from v12.check import server


def originals():
    files = [SOURCE/(name+".json") for name in PINS]+[RAW/n for n in SOURCES if (RAW/n).exists()]
    return {f:sha256(f.read_bytes()).hexdigest() for f in files}


def verify_http(url):
    main,report = "/demo/v18/workspace","/demo/v18/report"
    with httpx.Client(base_url=url,trust_env=False,timeout=15) as c:
        def login(user,password):
            token = c.post("/api/v1/auth/login",json=dict(username=user,password=password)).raise_for_status()
            c.headers["Authorization"] = "Bearer "+token.json()["data"]["token"]

        info = c.get("/demo/status").raise_for_status().json()
        require(info["trial_readonly"] and info["cpu"] and info["version"]=="18.0","wrong profile")
        require(all(c.get(p).status_code==401 for p in (main,report)),"guest")
        login("k8s_owner","admin123")
        require(all(c.get(p).status_code==403 for p in (main,report)),"scoped user")
        login("engineer","engineer123")
        data = workspace()
        reads = []
        for _ in range(30):
            start = perf_counter()
            response = c.get(main).raise_for_status()
            value = response.json()
            reads.append((perf_counter()-start)*1000)
            require(response.headers["cache-control"]=="no-store" and data==value,"workspace")
        previous = {k:json.loads((SOURCE/(k+".json")).read_bytes()) for k in list(PINS)[:3]}
        old_bytes = len(json.dumps(previous,ensure_ascii=False,separators=(",",":")).encode())
        scopes = [{},{"focus":"priority"},{"year":"2021","party":"agency","focus":"new_gap"},
                  {"q":"GY-"+data["rows"][-1][0]}]
        timings = []
        for filters in scopes:
            scope,rows = select(data,**filters)
            for fmt in ("html","csv","md"):
                start = perf_counter()
                r = c.get(report,params=dict(fmt=fmt,**filters)).raise_for_status()
                timings.append((perf_counter()-start)*1000)
                require(r.headers["cache-control"]=="no-store" and r.headers["x-report-rows"]==str(len(rows))
                        and r.headers["content-disposition"].endswith(fmt+'"'),"download")
                body = r.content.decode("utf-8-sig")
                require(scope in body and LIMIT in body and PINS["reconciliation"] in body,"summary")
                require(all((row[0] in body)==(row in rows) for row in data["rows"]),"report scope")
                if fmt=="csv":
                    require(len(list(csv.reader(StringIO(body))))==len(rows)+1,"csv length")
        for suffix in ["?q=..","?fmt=txt","?file=sample","?year=2019","?party=x","?q=a&q=b","?focus=z"]:
            require(c.get(report+suffix).status_code==400,"invalid request")
        require(c.get(report+"?year=2020&focus=new_gap").status_code==404,"no matches")
        login("admin","admin123")
        require(all(c.get(p).status_code==200 for p in (main,report)),"admin")
        blocked = []
        for method,target in [(m,p) for p in (main,report) for m in ("POST","PUT","PATCH","DELETE")]+[
                ("POST","/demo/v18/approve"),("POST","/demo/v18/retry"),("GET","/demo/v18/raw"),
                ("GET","/openapi.json"),("GET","/docs"),("GET","/api/v1/sessions"),("POST","/api/v1/chat"),
                ("POST","/demo/v18/upload"),("POST","/demo/v15/diagnose"),("GET","/demo/v17/evidence"),
                ("POST","/api/v1/feedback")]:
            require(c.request(method,target).status_code==403,"closed endpoint")
            blocked.append(method+" "+target)
        return dict(reads=len(reads),rows=len(data["rows"]),guest=401,restricted=403,blocked=blocked,
                    p95_ms=round(sorted(reads)[28],3),v17_json_bytes=old_bytes,v18_json_bytes=len(response.content),
                    exports=len(timings),slowest_report_ms=round(max(timings),3),invalid_filters=8)


def main():
    shots = WORK/"shots"
    shots.mkdir(exist_ok=True,parents=True)
    before = originals()
    with TemporaryDirectory(dir=WORK) as tmp:
        folder = Path(tmp)
        offline = folder/"annual.html"
        for name, content in examples().items():
            (folder/name).write_bytes(content)
        with server(folder) as (port,seconds):
            url = f"http://127.0.0.1:{port}"
            result = verify_http(url)
            print("API OK",flush=True)
            browser = json.loads(subprocess.check_output(["node","web/scripts/v18-check.mjs",url,offline.as_uri()],
                cwd=ROOT,env=dict(os.environ,OPSPILOT_QA_SHOTS=str(shots)),timeout=100))
    require(originals()==before,"inputs changed")
    doc = dict(http=result,ready_seconds=seconds,browser=browser,files_unchanged=len(before),shutdown=True)
    (WORK/"trial.json").write_text(json.dumps(doc,indent=2),encoding="utf8")
    print(doc)


if __name__=="__main__":
    main()
