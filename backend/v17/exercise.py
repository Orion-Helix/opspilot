"""Synthetic signed replay. Ephemeral test keys stay in memory. No external authority."""
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from v16.cases import make,templates
from .field import encoded,projection,vote,verify,fingerprint,ROUTES
from .inputs import require

FAULTS=("alias","missing_handoff","expired","no_scope","old_version","old_head","missing_source",
        "bad_origin","shared_path","one_machine","missing_vote","revoked_actor","wrong_shift",
        "unregistered_boot","wrong_vote","tamper","same_key","wrong_basis","truncated","wrong_case")


def build(sample,mode,fail="",limit=None):
    doc=make(sample,mode,"example")
    if limit is not None:
        doc["rows"]=doc["rows"][:limit]
    doc["version"]=7
    actors={"alpha":dict(principal="p1",shift="a",role="reviewer",active=True),
            "beta":dict(principal="p2",shift="b",role="approver",active=True)}
    orgs={}
    claim=doc["header"]["claim"]
    for i,r in enumerate(ROUTES):
        orgs[r]=dict(host="lab-"+r,boots=[r],**{k:(claim[k][i] if i<3 else
               doc["rows"][0]["proof"][k]) for k in ("owner","path","mapping")})
    orgs["observer"]=dict(host="lab-c",boot=doc["header"]["observer"])
    if mode=="reboot":
        # Registered restarted instance. Its old clock sample must still be rejected.
        orgs["archive"]["boots"].append("new")
    keys={k:Ed25519PrivateKey.generate() for k in [*actors,*orgs]}
    for k,item in {**actors,**orgs}.items():
        item["public"]=keys[k].public_key().public_bytes_raw().hex()
    for r in doc["rows"]:
        r["shift"]="a" if r["seq"]<3 else "b"
    if fail=="wrong_basis":
        doc["rows"][2]["review"]["basis"]="stale"
    if fail=="truncated":
        doc["rows"]=doc["rows"][1:]
    sig={r:keys[r].sign(encoded(projection(doc,r))).hex() for r in orgs}
    votes={str(r["seq"]):keys[r["review"]["actor"]].sign(encoded(vote(doc,r))).hex()
           for r in doc["rows"] if r["review"]}
    token=next((r["review"]["ticket"] for r in doc["rows"] if r["review"]),None)
    auth={"scope":"redacted-settlement-readonly","from":100,"until":200,"head":fingerprint(doc),
          "case":doc["header"]["alert"]["key"],"latest":7,"authorities":orgs,"staff":actors,
          "handoffs":[["a","b",token]] if token else []}
    if fail=="alias":actors["beta"]["principal"]="p1"
    if fail=="missing_handoff":auth["handoffs"]=[]
    if fail=="expired":auth["until"]=150
    if fail=="no_scope":auth["scope"]="none"
    if fail=="old_version":auth["latest"]=8
    if fail=="old_head":auth["head"]="other"
    if fail=="missing_source":del sig["processor"]
    if fail=="bad_origin":sig["archive"]=sig["merchant"]
    if fail=="shared_path":orgs["archive"]["path"]=claim["path"][0]
    if fail=="one_machine":
        for x in orgs.values():x["host"]="lab"
    if fail=="missing_vote":del votes["3"]
    if fail=="revoked_actor":actors["beta"]["active"]=False
    if fail=="wrong_shift":actors["beta"]["shift"]="a"
    if fail=="unregistered_boot":orgs["issuer"]["boots"]=[]
    if fail=="wrong_vote":votes["3"]=votes["2"]
    if fail=="tamper":
        doc["rows"][1]["proof"]["owner"]="fake"
        auth["head"]=fingerprint(doc)
    if fail=="same_key":actors["beta"]["public"]=actors["alpha"]["public"]
    if fail=="wrong_case":auth["case"]="other"
    return auth,dict(doc=doc,sources=sig,votes=votes)


def exercise():
    samples=list(templates())
    counters={k:0 for k in FAULTS}
    closed=reopened=0
    for s in samples:
        for k in ("two_person","revoke","reopen"):
            out=verify(*build(s,k),150)
            hist=out["history"]
            require(out["handoffs"]==1 and hist[2]["review"]=="closed" and not out["writeback"],"closure")
            closed+=1
            if k!="two_person":
                require(hist[-1]["withdraw"] and hist[-1]["review"]=="open","reopen")
                reopened+=1
        for k in FAULTS:
            policy,bundle=build(s,"reopen",k)
            try:
                verify(policy,bundle,150)
            except (KeyError,ValueError):
                counters[k]+=1
            else:
                raise RuntimeError("stop: unsafe approval "+k)
    return dict(synthetic=True,templates=len(samples),closed=closed,reopened=reopened,
          blocked=counters,live_reviews=0)


if __name__=="__main__":
    from .inputs import record
    out=exercise()
    require(out["templates"]==20,"templates")
    record("reviews.json",out)
    print(out)
