"""Air-gapped verification of independently approved, de-identified evidence releases."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import time
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from v16.engine import ROUTES,replay,fingerprint
from v16.review import unique
from .inputs import require


def encoded(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(",",":")).encode("ascii")


def signature(public,sig,body):
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public)).verify(bytes.fromhex(sig),encoded(body))
    except (InvalidSignature,ValueError,TypeError):
        raise ValueError("signature") from None


def projection(doc,role):
    """Never ask one operator to attest another operator's source values."""
    if role=="observer":
        return ["opspilot/v17",role,doc]
    material=[]
    for r in doc["rows"]:
        frame=r["frame"]
        value={"merchant":frame["books"],"issuer":frame["statements"],
               "processor":[frame["checks"],frame["storage"]],"archive":r["proof"]}[role]
        clock=r["timing"][role]
        stamp=None if clock is None else [clock[k] for k in ("boot","generated","query")]
        material.append([r["seq"],frame["query"],stamp,value])
    return ["opspilot/v17",role,doc["version"],doc["header"]["alert"],material]


def vote(doc,row):
    return ["opspilot/v17/review",doc["version"],doc["header"]["alert"]["key"],
            row["review"],row["shift"]]


def host_checks(policy,doc,sigs):
    authorities=policy["authorities"]
    require(set(authorities)==set(sigs)=={*ROUTES,"observer"},"sources")
    claim=doc["header"]["claim"]
    require(len({s["host"] for s in authorities.values()})>=2 and
            all(s["host"] for s in authorities.values()),"physical scope")
    require(authorities["observer"]["host"]!=authorities["archive"]["host"],"same host")
    require(len({authorities[r]["owner"] for r in ROUTES})==4,"operator reuse")
    for role,a in authorities.items():
        signature(a["public"],sigs[role],projection(doc,role))
        if role=="observer":
            require(a["boot"]==doc["header"]["observer"],"observer mismatch")
            continue
        for field in ("owner","path","mapping"):
            require(a[field],"source identity")
            if role!="archive":
                require(a[field]==claim[field][ROUTES.index(role)],"unregistered source")
            else:
                require(a[field] not in claim[field],"dependent source")
                for row in doc["rows"]:
                    if row["proof"] is not None:
                        require(row["proof"][field]==a[field],"origin")
        for row in doc["rows"]:
            clock=row["timing"][role]
            if clock is not None:
                require(clock["boot"] in a["boots"],"uncatalogued boot")


def verify(policy,bundle,now):
    doc=bundle["doc"]
    require(policy["scope"]=="redacted-settlement-readonly" and
            type(policy["from"]) is int and type(policy["until"]) is int and
            policy["from"]<=now<policy["until"],"scope expired")
    require(type(doc["version"]) is int and doc["version"]>0 and doc["version"]==policy["latest"]
            and fingerprint(doc)==policy["head"],"stale or incomplete release")
    require(1<=len(doc["rows"])<=128 and doc["header"]["alert"]["key"]==policy["case"],"coverage")
    people=policy["staff"]
    keys=[v["public"] for v in list(people.values())+list(policy["authorities"].values())]
    require(len({bytes.fromhex(k) for k in keys})==len(keys),"key reuse")
    require(doc["header"]["roles"]=={k:v["role"] for k,v in people.items()},"roles")
    host_checks(policy,doc,bundle["sources"])
    review=bundle["votes"]
    pending=None
    handoffs=0
    used=set()
    for row in doc["rows"]:
        ev=row["review"]
        if not ev:
            continue
        person=people[ev["actor"]]
        require(person["principal"] and person["shift"]==row["shift"] and
                person["active"] is True and ev["seq"]==row["seq"] and
                ev["case"]==policy["case"],"review context")
        seq=str(row["seq"])
        signature(person["public"],review[seq],vote(doc,row))
        used.add(seq)
        if ev["kind"]=="propose":
            require(person["role"]=="reviewer","proposer")
            pending=(person["principal"],row["shift"])
        elif ev["kind"]=="approve":
            require(pending and pending[0]!=person["principal"] and person["role"]=="approver",
                    "same person or missing proposal")
            if pending[1]!=row["shift"]:
                require([pending[1],row["shift"],ev["ticket"]] in policy["handoffs"],"missing handoff")
                handoffs+=1
            pending=None
        else:
            require(ev["kind"]=="revoke" and person["role"]=="approver","event type")
            pending=None
    require(used==set(review),"extra event")
    states=replay(doc)
    intervals=[]
    for row,s in zip(doc["rows"],states,strict=True):
        if row["review"]:
            require(s["reason"]=={"propose":"proposed","approve":"reviewed","revoke":"revoked"}[
                row["review"]["kind"]],"invalid review transition")
        require(not s["auto_retry"],"retry")
        # Only within-cut samples are eligible. Preserve the bounds imposed by clock uncertainty.
        for route in ROUTES:
            if s["availability"][route]!="ok":
                continue
            clock=row["timing"][route]
            earliest=clock["generated"]-clock["high"]
            latest=clock["generated"]-clock["low"]
            require(row["request"]<=earliest<=latest<=clock["receive"]<=row["cut"],"time interval")
            intervals.append(dict(seq=s["seq"],source=route,
                generation_us=[earliest-row["request"],latest-row["request"]],
                transit_us=[clock["receive"]-latest,clock["receive"]-earliest],
                wait_us=row["cut"]-clock["receive"],read_us=row["returned"]-row["cut"]))
    return dict(readonly=True,handoffs=handoffs,writeback=False,rounds=len(states),
       time_ranges=intervals,
       history=[{k:s[k] for k in ("seq","review","action","withdraw","reason")} for s in states])


def load(policy_path,bundle_path,pin):
    require(policy_path.stat().st_size<1024*1024 and bundle_path.stat().st_size<8*1024*1024,"size")
    a,b=policy_path.read_bytes(),bundle_path.read_bytes()
    require(sha256(a).hexdigest()==pin,"untrusted manifest")
    result=verify(json.loads(a,object_pairs_hook=unique),json.loads(b,object_pairs_hook=unique),int(time()))
    require(a==policy_path.read_bytes() and b==bundle_path.read_bytes(),"input changed")
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("policy",type=Path)
    p.add_argument("bundle",type=Path)
    p.add_argument("--pin",required=True)
    a=p.parse_args()
    try:
        print(json.dumps(load(a.policy,a.bundle,a.pin)))
    except (ValueError,TypeError,OSError,KeyError,IndexError,RecursionError,OverflowError,
            AttributeError,StopIteration):
        raise SystemExit("Stopped. No settlement decision. Refer to the independent review authority.") from None
