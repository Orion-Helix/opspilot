"""Controlled transformations for synthetic protocol checks."""
from copy import deepcopy
import json
import random
from hashlib import sha256
from v13.posthoc import flip as flip_book
from v15.cases import invert_statement,flip
from .bank import ROOT
from .engine import ROUTES,fingerprint

# Expected payment (T), deliberate abstention (-). Paired controls share a template.
PLAN={
 "normal":("三方一致且原始依据独立","TTTT"),
 "wrong":("三方同时报错","----"),
 "wrong_map":("三方共用错误订单映射","----"),
 "wrong_late":("三方同错，外部凭据迟到","----"),
 "wrong_lost":("三方同错，外部凭据缺失","----"),
 "one_origin":("外部记录与处理方同源","----"),
 "same_map":("外部记录复用三方映射","----"),
 "same_path":("外部记录走处理方通道","----"),
 "unbound":("同金额的其他交易","----"),
 "offset":("四台主机正负偏差","TTTT"),
 "cutoff":("证据恰好在截止时收到","TTTT"),
 "after":("迟到一微秒","--TT"),
 "future":("远端时钟突然前跳","----"),
 "past":("远端时钟突然回拨","----"),
 "wide":("时钟校准不确定性过大","----"),
 "reboot":("来源重启后沿用旧校准","----"),
 "proof_gap":("确认后外部凭据中断","T---"),
 "pending":("争议消失，仍待复核","----"),
 "two_person":("双人签核后关闭","--TT"),
 "self":("提议人自行批准","----"),
 "stale":("签核引用旧证据","----"),
 "interrupted":("签核时凭据缺失","----"),
 "reopen":("关闭后发现新冲突","--T-"),
 "revoke":("人工撤销已完成的复核","--T-"),
}
SCOPES={"two_person","self","stale","interrupted","reopen","revoke","pending"}


def read(p):
    return json.loads(p.read_bytes())


def templates(primary=False):
    """Public tests generate their own fixtures. No archived transaction records."""
    if primary:
        raise ValueError("This release only supports the in-memory test scenarios.")
    from .synthetic import scenarios
    yield from scenarios()


def forge(f,truth):
    for check in f["checks"]:
        check["state"]=flip(truth)
    f["storage"]["ticket"]["state"]=flip(truth)
    f["books"]=[flip_book(b) for b in f["books"]]
    f["statements"]=[invert_statement(s) for s in f["statements"]]


def make(sample,name,uid):
    a,v,truth=sample
    claim=dict(order=uid+"-o",authorization=uid+"-a",owner=["m","p","i"],path=["m1","p1","i1"],
               mapping=["shared"]*3)
    header=dict(alert=a,claim=claim,observer="collector-A",
         context={k:v[k] for k in ("log","journal","registry")},
         roles={"alpha":"reviewer","beta":"approver"})
    rows=[]
    for i,frame in enumerate(v["frames"],1):
        f=deepcopy(frame)
        proof=dict(**{k:a[k] for k in ("key","trace","span","units","currency")},
                   owner="audit",path="direct",mapping="original",event=uid+"-event",state=truth,
                   order=claim["order"],authorization=claim["authorization"])
        if name.startswith("wrong") or name=="all_four":
            forge(f,truth)
        if name=="all_four":
            proof["state"]=flip(truth)
        if name=="wrong_map":
            proof["authorization"]=uid+"-different"
        if name=="unbound":
            proof["key"]="0"*24
        if name=="one_origin":
            proof["owner"]="p"
        if name=="same_map":
            proof["mapping"]="shared"
        if name=="same_path":
            proof["path"]="p1"
        if name in SCOPES and (i==1 or (i==4 and name=="reopen")):
            proof["state"]=flip(truth)
        t=i*1_000_000
        clocks={}
        for j,role in enumerate(ROUTES):
            off=([120,-300,75,-180][j]*1_000_000 if name=="offset" else (j-1)*7000)
            clocks[role]=dict(query=f["query"],boot=role,sample_boot=role,
                generated=t+30_000+off,low=off-100,high=off+100,
                calibrated=t-20_000,receive=t+50_000+j*100)
        rc=clocks["archive"]
        if name=="wrong_lost" or (name=="proof_gap" and i==2) or (name=="interrupted" and i==3):
            clocks["archive"]=proof=None
        if name in ("wrong_late","after") and i<=2:
            rc["receive"]=t+100_001
        if name=="cutoff":
            rc["receive"]=t+100_000
        if name in ("future","past") and i==1:
            clocks["issuer"]["generated"]+=(1 if name=="future" else -1)*120_000_000
        if name=="wide":
            rc["low"]-=60_000
        if name=="reboot" and i==1:
            rc["boot"]="new"
        review=None
        if name in SCOPES-{"pending"} and (i in (2,3) or (i==4 and name=="revoke")):
            basis=fingerprint([claim,proof,f["storage"]["entry"],f["statements"][0]["id"]])
            review=dict(kind={2:"propose",3:"approve",4:"revoke"}[i],actor="alpha" if i==2 or name=="self" else "beta",
                    seq=i,ticket=fingerprint([a["key"],claim["order"],1]),case=a["key"],
                    basis="stale" if name=="stale" and i==3 else basis)
        rows.append(dict(seq=i,observer=header["observer"],request=t,cut=t+100_000,returned=t+120_000,
                         frame=f,proof=proof,timing=clocks,review=review))
    return dict(header=header,rows=rows)


def dataset(primary=False):
    rng=random.Random(16317 if primary else 61703)
    cases=[(sample,name) for sample in templates(primary) for name in PLAN]
    rng.shuffle(cases)
    public,private={},{}
    for sample,name in cases:
        uid="%024x"%rng.getrandbits(96)
        truth=sample[2]
        public[uid]=make(sample,name,uid)
        private[uid]=dict(group=name,truth=truth,
                          expected=[truth if v=="T" else None for v in PLAN[name][1]])
    return public,private
