"""Online decisions. No case ID, fault plan, expected label, UI text, clock or future frame."""
from v13.diagnose import journal, service, ledger, match, ID, BAD, TERMINAL
from v13.guarded import Guarded

BOUND = (*ID,"units","currency")


class Hold(Exception):
    pass


def check(condition, reason):
    if not condition:
        raise Hold(reason)


class CrossCheck:
    """Every terminal needs a fresh query and a matching, separately collected posting."""
    def __init__(self, alert, rows, events, registry):
        self.a = alert
        self.registered,self.finished,self.total = journal(alert,rows)
        self.received,self.events,self.refs = service(alert,events,registry)
        if not self.received<=self.finished:
            self.total = None
        self.used = set()
        self.confirmed = None
        self.prior = None
        self.blocked = False

    def verify(self, frame, local):
        q = frame["query"]
        check(isinstance(q,str) and q, "missing_query")
        check(q not in self.used, "reused_query")
        self.used.add(q)
        items = frame["checks"]
        if not items:
            if local & TERMINAL:
                raise Hold("local_pair" if "settled" in self.events else "local_only")
            raise Hold("pending")
        current = [r for r in items if r["query"]==q]
        check(current,"old_only")
        check(len(self.refs)==1 and self.a["span"] in self.received, "missing_link")
        ref = next(iter(self.refs))
        for r in current:
            check(match(r,self.a,BOUND) and r["ref"]==ref, "binding")
            check(r["id"] and r["seq"]==1 and r["state"] in TERMINAL,"invalid_final")
        check(all(r==current[0] for r in current),"receipt_conflict")
        ticket = {k:v for k,v in current[0].items() if k!="query"}
        sql = frame["storage"]
        check(sql and sql["query"]==q,"no_posting")
        check(match(sql["order"],self.a,BOUND) and sql["order"]["ref"]==ref,"binding")
        check(sql["entry"]==ticket["id"] and sql["ticket"]==ticket,"posting_conflict")
        check(not self.blocked and (self.confirmed is None or self.confirmed==ticket),"changed_final")
        self.confirmed = ticket
        return ticket["state"]

    def observe(self,frame):
        states = set()
        payment = None
        try:
            for book in frame["books"]:
                states.add(ledger(self.a,book))
            payment = self.verify(frame,states)
            why = "verified_override" if states & (TERMINAL-{payment}) else "verified"
        except Hold as e:
            why = str(e)
            if why=="changed_final":
                self.blocked = True
        except BAD:
            why = "invalid_evidence"
        withdraw = self.prior is not None and self.prior!=payment
        manual = payment is None and (why!="pending" or self.confirmed is not None)
        self.prior = payment
        low = len(self.received | self.finished)
        stage = ("processing" if "processing" in self.events else "received" if self.a["span"] in self.received
                 else "registered" if self.a["span"] in self.registered else "unknown")
        answer = dict(registered=len(self.registered),finished=len(self.finished),minimum=low,total=self.total,
                      retry=True if low>=2 else False if self.total==1 else None,stage=stage,
                      payment=payment,withdraw=withdraw,review=manual)
        action = "manual_review" if manual else "read_only" if not payment else (
                 "respect_abort" if payment=="aborted" else "do_not_resubmit")
        return dict(answer=answer,action=action,reason=why,auto_retry=False)


def stream(alert, view, policy="crosscheck"):
    workers = {"guarded":Guarded, "crosscheck":CrossCheck}
    worker = workers[policy](alert,view["journal"],view["log"],view["registry"])
    out = []
    for f in view["frames"]:
        obs = worker.observe(f)
        out.append(dict(slot=f["slot"],seen=f["seen"],answer=obs["answer"],reason=obs["reason"],
                        action=obs["action"],auto_retry=obs["auto_retry"]))
    return out
