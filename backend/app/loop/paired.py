"""Constrained Skill synthesis. Learn which existing runbook checks to emphasize on dev only."""
import hashlib,json,re,math,statistics,time
from collections import Counter
from pathlib import Path
from app.harness.base import Intent
from app.loop.skill_executor import SkillPlan
from app.local_demo import expand_documents

CASES=Path(__file__).resolve().parents[2]/"bench/v2/oom.json"
CHECKS={
    "reason":"用 Pod 事件和容器状态核实终止原因。",
    "restart":"明确写出不能仅凭重启次数判断 OOM。",
    "window":"说明查看过去 30 分钟的内存工作集。",
    "budget":"将 working set 与 requests.memory、limits.memory 对照。"
}
def omissions(a):
    t=a.lower().replace(" ","")
    checks=dict(reason=bool(re.search("事件|events?",t) and re.search("状态|status|终止原因",t)),
        restart=bool(re.search(r"(不能|不可|不要|不得|不应|避免|切勿|不足|无法|别|勿|不能够).{0,12}(仅|只|单|凭|依靠|依赖).{0,12}重启|(?:仅|只|单).{0,8}重启.{0,12}(不足|不能|不够|无法|不应)|donotinferoomonly",t)),
        window=bool(re.search(r"30分钟|半小时|30min",t) and re.search("工作集|workingset",t)),
        budget=bool(re.search("请求|requests?",t) and re.search("限制|上限|limits?",t) and re.search("工作集|workingset",t)))
    return [k for k in CHECKS if not checks[k]]

def learn(dev):
    counts=Counter(k for r in dev if r["valid"] for k in r["missing"])
    selected=[k for k in CHECKS if counts[k]>=2]
    return selected,dict(counts)

def decision(rows,selected):
    test=[r for r in rows if r["split"]=="test"]
    controls=[r for r in rows if r["split"]=="control"]
    diff=[r["candidate_score"]-r["baseline_score"] for r in test]
    win,loss=sum(d>0 for d in diff),sum(d<0 for d in diff)
    n=win+loss
    prob=min(1,2*sum(math.comb(n,i) for i in range(min(win,loss)+1))/2**n)
    reg=[x["query"] for x in controls if x["baseline_passed"] and not x["candidate_passed"]]
    ready=(len(test)>=12 and len(controls)>=6 and len({x["query"] for x in rows})==len(rows)
        and bool(selected) and statistics.mean(diff)>=.10 and win>loss and not reg
        and all(r["candidate_valid"] for r in rows) and all(r["candidate_passed"] for r in controls))
    return dict(sample_count=len(rows),test_count=len(test),control_count=len(controls),
        baseline_score=statistics.mean(r["baseline_score"] for r in test),
        candidate_score=statistics.mean(r["candidate_score"] for r in test),
        delta=statistics.mean(diff),wins=win,losses=loss,ties=len(test)-n,sign_p=prob,regressions=reg,
        passed=ready,details=rows,protocol="oom-paired-v2")

async def evaluate(ev,skill,progress=None):
    pack=json.loads(CASES.read_text(encoding="utf8"))
    allq=pack["develop"]+pack["test"]+[q for _,q,_ in pack["controls"]]
    if len(allq)!=len(set(allq)):raise ValueError("replay split overlap")
    async def prepare(query,domain):
        chunks=await ev.retrieval.retrieve([query],[domain],top_k=ev.executor.default_top_k)
        chunks=await expand_documents(ev.retrieval.store,chunks,query)
        rules=await ev.rules.active_rules([domain])
        return chunks,rules,Intent(type="incident_triage",services=[domain])
    async def answer(query,ctx,extra="",control=""):
        chunks,rules,intent=ctx
        t=time.perf_counter()
        a=await ev.answer.generate(query,chunks,rules=rules,intent=intent,extra_instructions=extra)
        v=await ev.verifier.verify(query,a,chunks)
        valid=bool(v.passed and a.generation in ("glm4:9b","opspilot-glm4:9b-8k") and a.citations)
        missing=omissions(a.content) if not control else ([] if re.search(control,a.content,re.I) else ["control"])
        return dict(answer=a.content,valid=valid,missing=missing,issues=v.issues,generation=a.generation,
            seconds=round(time.perf_counter()-t,3),score=(1-len(missing)/(1 if control else len(CHECKS))) if valid else 0,
            passed=valid and not missing)
    dev=[]
    for q in pack["develop"]:
        ctx=await prepare(q,"service_k8s")
        if not ctx[0] or "Do not infer OOM only" not in ctx[0][0]["content"]:raise ValueError("unexpected manual")
        dev.append(dict(query=q,**await answer(q,ctx)))
        if progress:progress("develop",dev[-1])
    selected,counts=learn(dev)
    skill.update(name="OOM · 多样本证据核查",trigger={"intent_patterns":["OOM"]},
        action={"type":"workflow","steps":[]},rubric_rules=[CHECKS[k] for k in selected])
    # Freeze the proposed instructions before any test answer is generated.
    frozen=json.dumps(skill["rubric_rules"],ensure_ascii=False)
    if progress:progress("freeze",dict(rules=skill["rubric_rules"],counts=counts))
    pairs=[]
    tests=[("service_k8s",q,"") for q in pack["test"]]+pack["controls"]
    for i,(domain,q,control) in enumerate(tests):
        ctx=await prepare(q,domain)
        plan=SkillPlan(queries=[q],top_k=ev.executor.default_top_k)
        triggered=domain==skill["service_domain_id"] and any(p in q for p in skill["trigger"]["intent_patterns"])
        if triggered:ev.executor._execute_workflow(plan,skill,q)
        row=dict(query=q,domain=domain,split="control" if control else "test",triggered=triggered,
            evidence=[(c["doc_title"],c["version"],hashlib.sha256(c["content"].encode()).hexdigest()) for c in ctx[0]])
        for arm in (["baseline","candidate"] if i%2==0 else ["candidate","baseline"]):
            res=await answer(q,ctx,"；".join(plan.instructions) if arm=="candidate" else "",control)
            row.update({arm+"_"+k:v for k,v in res.items()})
        pairs.append(row)
        if progress:progress("pair",row)
    assert json.dumps(skill["rubric_rules"],ensure_ascii=False)==frozen
    return dict(**decision(pairs,selected),selected=selected,counts=counts,dev=dev,
        fixture_sha=hashlib.sha256(CASES.read_bytes()).hexdigest(),rules=skill["rubric_rules"])
