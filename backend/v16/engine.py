"""V16 read-only gate. All times are integer microseconds. No labels or case catalogue."""
from hashlib import sha256
import json
from v15.engine import ThreeWay

ROUTES=("merchant","processor","issuer","archive")
TERMINAL=("committed","aborted")
MAX_BAND=50_000
MAX_AGE=60_000_000


def fingerprint(value):
    return sha256(json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(",",":"),
                             allow_nan=False).encode("ascii")).hexdigest()


def time_gate(c,request,cut,returned,query):
    # All comparisons with the deadline use the receiving host's monotonic clock.
    if c is None:
        return "missing"
    received=c["receive"]
    if type(received) is not int or received<request:
        return "clock"
    if received>cut:
        return "late"
    gen,lo,hi,at=(c[k] for k in ("generated","low","high","calibrated"))
    if any(type(n) is not int for n in (gen,lo,hi,at)):
        return "clock"
    if not (c["boot"] and c["boot"]==c["sample_boot"] and 0<=request-at<=MAX_AGE
            and 0<=hi-lo<=MAX_BAND and request<=received<=cut<=returned):
        return "clock"
    if gen-hi<request or gen-lo>received:
        return "clock"
    if c["query"]!=query:
        return "stale"
    return "ok"


def wiring(alert,claim,proof):
    if not proof:
        return "missing"
    # Distinct capture and mapping authorities must both be documented by the
    # trusted exporter. Distinct text strings alone do not authenticate anyone.
    for field in ("owner","path","mapping"):
        if (not proof[field] or proof[field] in claim[field] or
                not all(claim[field]) or len(claim[field])!=3):
            return "dependent"
    if len(set(claim["owner"]))!=3 or len(set(claim["path"]))!=3:
        return "dependent"
    if (not claim["order"] or not claim["authorization"] or
            proof["order"]!=claim["order"] or proof["authorization"]!=claim["authorization"] or
            any(proof[k]!=alert[k] or not alert[k] for k in ("trace","span","key","currency","units"))
            or type(proof["units"]) is not int or type(alert["units"]) is not int or alert["units"]<=0
            or not proof["event"] or proof["state"] not in TERMINAL):
        return "binding"
    return "ok"


class Reader:
    def __init__(self,header):
        self.a=header["alert"]
        ctx=header["context"]
        self.worker=ThreeWay(self.a,ctx["journal"],ctx["log"],ctx["registry"])
        self.claim=header["claim"]
        self.roles=header["roles"]
        self.sequence=0
        self.last_end=-1
        self.boot=header["observer"]
        self.seen=set()
        self.incident=None
        self.proposal=None
        self.previous=None
        self.last_basis=None
        self.closed=False
        self.closed_ticket=None

    def dispute(self,seq):
        if not self.incident:
            self.incident=fingerprint([self.a["key"],self.claim["order"],seq])
        self.proposal=None

    def observe(self,row):
        seq=self.sequence+1
        if row["seq"]!=seq or type(row["seq"]) is not int:
            raise ValueError("history gap")
        self.sequence=seq
        start,cut,end=(row[k] for k in ("request","cut","returned"))
        if (not self.boot or row["observer"]!=self.boot or
                not all(type(v) is int for v in (start,cut,end)) or not self.last_end<start<=cut<=end):
            raise ValueError("observer discontinuity")
        self.last_end=end
        f=row["frame"]
        q=f["query"]
        if not isinstance(q,str) or not q or q in self.seen:
            raise ValueError("query replay")
        self.seen.add(q)
        clocks=row["timing"]
        states={key:time_gate(clocks[key],start,cut,end,q) for key in ROUTES}
        # No hidden evidence is passed to the stateful V15 reader or the reviewer.
        visible=dict(f)
        if states["merchant"]!="ok":
            visible["books"]=[]
        if states["processor"]!="ok":
            visible.update(checks=[],storage=None)
        if states["issuer"]!="ok":
            visible["statements"]=[]
        core=self.worker.observe(visible)
        payment=core["answer"]["payment"]
        archive=row["proof"] if states["archive"]=="ok" else None
        check=wiring(self.a,self.claim,archive)
        basis=None
        if core["locked"] or core["reason"] in ("processor_invalid","merchant_invalid",
                 "issuer_balance","issuer_identity","issuer_stale","issuer_changed","issuer_split"):
            reason="triad_conflict"
        elif "clock" in states.values() or "stale" in states.values():
            reason="clock"
        elif check in ("binding","dependent"):
            reason=check
        elif "late" in states.values():
            reason="late"
        elif check!="ok" or not payment or not all(v=="ok" for v in states.values()):
            reason="missing"
        elif archive["state"]!=payment:
            reason="contradiction"
        else:
            basis=fingerprint([self.claim,archive,visible["storage"]["entry"],
                               next(x["id"] for x in visible["statements"] if x["query"]==q)])
            reason="changed" if self.last_basis and basis!=self.last_basis else "verified"
        event=row.get("review")
        if reason!="verified":
            if reason not in ("late","missing") or self.previous or self.incident or event is not None:
                self.dispute(seq)
        elif event is not None:
            valid=(event["case"]==self.a["key"] and event["seq"]==seq and
                   type(event["seq"]) is int and event["basis"]==basis and
                   self.incident and event["ticket"]==self.incident)
            actor=event["actor"]
            role=self.roles.get(actor)
            if (event["kind"]=="revoke" and role=="approver" and self.closed and
                    event["ticket"]==self.closed_ticket and type(event["seq"]) is int and
                    event["case"]==self.a["key"] and event["basis"]==self.last_basis and
                    event["seq"]==seq):
                self.dispute(seq)
                reason="revoked"
            elif valid and event["kind"]=="propose" and role=="reviewer" and not self.proposal:
                self.proposal=(actor,basis)
                reason="proposed"
            elif (valid and event["kind"]=="approve" and role=="approver" and self.proposal and
                  self.proposal[0]!=actor and self.proposal[1]==basis):
                self.closed_ticket=self.incident
                self.incident=self.proposal=None
                self.closed=True
                reason="reviewed"
            else:
                self.dispute(seq)
                reason="invalid_review"
        elif self.incident:
            reason="pending_review"
        emit=payment if reason in ("verified","reviewed") and not self.incident else None
        if emit:
            self.last_basis=basis
        withdrawn=bool(self.previous and self.previous!=emit)
        self.previous=emit
        if self.incident:
            self.closed=False
        return dict(seq=seq,answer=emit,reason=reason,withdraw=withdrawn,
                    review="pending" if self.proposal else "open" if self.incident else
                           "closed" if self.closed else "none",
                    action="manual" if self.incident else "wait" if not emit else "observe",
                    ticket=self.incident,triad=core["sources"],origin=archive["state"] if archive else None,
                    availability=states,auto_retry=False)


def replay(doc):
    if not 1<=len(doc["rows"])<=128:
        raise ValueError("invalid length")
    worker=Reader(doc["header"])
    return [worker.observe(row) for row in doc["rows"]]
