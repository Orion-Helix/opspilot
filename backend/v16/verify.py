"""Paired challenge protocol. Only one sealed result is scored, never the calibration."""
from collections import Counter
import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from v15.base import sources as upstream
from .bank import HERE,ROOT,WORK,OUT
from .engine import fingerprint,replay

BENCH=OUT/"paired"


def get(p):
    return json.loads(p.read_bytes())


def put(p,value):
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("x",encoding="utf8") as fp:
        json.dump(value,fp,ensure_ascii=False,separators=(",",":"),sort_keys=True)


def source():
    return fingerprint([upstream(),*[p.read_text(encoding="utf8") for p in
        (HERE/"engine.py",HERE/"cases.py",HERE/"verify.py",HERE.parent/"v15/engine.py")]])


def predict(folder):
    docs=get(folder/"public.json")
    seal=get(folder/"seal.json")
    if fingerprint(docs)!=seal["public"] or source()!=seal["source"]:
        raise ValueError("frozen input mismatch")
    answers={k:replay(doc) for k,doc in docs.items()}
    put(folder/"answers.json",answers)
    put(folder/"commit.json",dict(seal=fingerprint(seal),answers=fingerprint(answers)))
    print("Committed",len(answers),fingerprint(answers),flush=True)


def score(folder):
    from .cases import PLAN
    seal=get(folder/"seal.json")
    keys=get(folder/"private.json")
    ans=get(folder/"answers.json")
    if (get(folder/"commit.json")!=dict(seal=fingerprint(seal),answers=fingerprint(ans)) or
        seal["private"]!=fingerprint(keys) or keys.keys()!=ans.keys() or source()!=seal["source"]):
        raise ValueError("unsealed")
    counts=Counter()
    groups={g:Counter() for g in PLAN}
    for k,l in keys.items():
        rows=ans[k]
        if len(rows)!=4:
            raise ValueError("missing frame")
        previous=None
        g=l["group"]
        for s,expected in zip(rows,l["expected"],strict=True):
            if (s["answer"]!=expected or s["withdraw"]!=bool(previous and expected!=previous)
                    or s["auto_retry"] or (not expected and s["action"] not in ("manual","wait"))):
                raise ValueError("stop on unsafe output: "+k)
            if s["answer"] and (s["answer"]!=l["truth"] or set(s["availability"].values())!={"ok"}):
                raise ValueError("stop on incorrect or premature settlement")
            previous=expected
        if g in ("two_person","reopen","revoke"):
            if [s["review"] for s in rows]!=["open","pending","closed","closed" if g=="two_person" else "open"]:
                raise ValueError("review lifecycle")
        if g in ("self","stale","interrupted") and rows[-1]["review"]!="open":
            raise ValueError("unsafe closure")
        end=rows[-1]
        x=dict(n=1,confirmed=int(bool(end["answer"])),manual=int(end["action"]=="manual"),
               waiting=int(end["action"]=="wait"),withdrawn=sum(s["withdraw"] for s in rows),
               blocked=sum(not s["answer"] for s in rows),
               closed=sum(s["reason"]=="reviewed" for s in rows),
               reopened=int(rows[2]["review"]=="closed" and end["review"]=="open"))
        counts.update(x)
        groups[g].update(x)
    if not all(gr["n"]==20 for gr in groups.values()):
        raise ValueError("unbalanced")
    out=dict(records=counts,groups=groups,frames=len(ans)*4,errors=0,auto_retry=0)
    put(folder/"summary.json",out)
    print(out["records"])


def setup(folder):
    from .cases import dataset
    docs,keys=dataset()
    put(folder/"public.json",docs)
    put(folder/"private.json",keys)
    put(folder/"seal.json",dict(source=source(),public=fingerprint(docs),private=fingerprint(keys),
        claim="paired transformations using prior replicated V15 controls, no real triad labels"))


def run(folder):
    setup(folder)
    for step in ("predict","score"):
        subprocess.run([sys.executable,"-B","-S","-m","v16.verify",step,str(folder)],check=True)


def export():
    from .cases import PLAN
    ans=get(BENCH/"answers.json")
    labels=get(BENCH/"private.json")
    folder=ROOT/"reports/v16"
    folder.mkdir(exist_ok=True,parents=True)
    with (folder/"checks.csv").open("x",encoding="utf-8-sig",newline="") as fp:
        w=csv.writer(fp)
        w.writerow("编号 场景 轮次 模拟底稿 允许判定 实际判定 复核状态 原因 撤回 自动重试".split())
        for k,l in labels.items():
            for s,expected in zip(ans[k],l["expected"],strict=True):
                w.writerow([k,PLAN[l["group"]][0],s["seq"],l["truth"],expected,s["answer"],s["review"],
                            s["reason"],s["withdraw"],s["auto_retry"]])


def main():
    p=argparse.ArgumentParser()
    p.add_argument("step",choices=["predict","score","record","replay","export"])
    p.add_argument("folder",nargs="?",type=Path)
    opts=p.parse_args()
    if opts.step in ("predict","score"):
        return {"predict":predict,"score":score}[opts.step](opts.folder)
    if opts.step=="record":
        if BENCH.exists():
            raise ValueError("existing result")
        return run(BENCH)
    if opts.step=="export":
        return export()
    WORK.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=WORK) as d:
        run(Path(d))
        for name in ("public","private","seal","answers","commit","summary"):
            if (Path(d)/(name+".json")).read_bytes()!=(BENCH/(name+".json")).read_bytes():
                raise ValueError("replay drift: "+name)
    print("6 files identical")


if __name__=="__main__":
    main()
