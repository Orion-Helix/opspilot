"""Read-only, online decisions. No access to assignments, release schedules or future reads."""
from v13.diagnose import BAD, ledger, match, TERMINAL
from v14.engine import CrossCheck, Hold, BOUND, check


def statement(alert, frame):
    rows = frame["statements"]
    check(rows,"issuer_missing")
    current = [r for r in rows if r["query"]==frame["query"]]
    check(current,"issuer_stale")
    x = current[0]
    check(all(r==x for r in current),"issuer_split")
    check(match(x,alert,BOUND) and x["code"]==alert["mandate"] and
          x["code"] and x["id"] and x["state"] in TERMINAL,"issuer_identity")
    units = alert["units"]
    delta = units if x["state"]=="committed" else 0
    check(all(type(n) is int for n in (units,x["units"],x["credit"],x["debit"])) and units>0
          and x["debit"]==-delta and x["credit"]==delta,"issuer_balance")
    return x


class ThreeWay:
    def __init__(self,a,journal,log,registry):
        self.a = a
        self.proc = CrossCheck(a,journal,log,registry)
        self.hold = False
        self.prior = None
        self.published = None
        self.bank_event = None

    def observe(self,f):
        core = self.proc.observe(f)
        a = core["answer"]
        merchant,processor,issuer = None,a["payment"],None
        issue = None
        try:
            states = {ledger(self.a,r) for r in f["books"]}
            check(len(states)<=1,"merchant_split")
            if states:
                merchant = states.pop()
                if merchant not in TERMINAL:
                    merchant = None
        except BAD+(Hold,):
            issue = "merchant_invalid"
        try:
            x = statement(self.a,f)
            check(self.bank_event in (None,(x["id"],x["state"])),"issuer_changed")
            self.bank_event = x["id"],x["state"]
            issuer = x["state"]
        except Hold as err:
            issue = issue or str(err)
        except BAD:
            issue = issue or "issuer_identity"
        present = {v for v in (merchant,processor,issuer,self.published) if v}
        disagreement = len(present)>1 or issue in ("issuer_changed","issuer_split")
        if disagreement or core["reason"] in ("changed_final","receipt_conflict"):
            self.hold = True
        if disagreement:
            reason = issue if issue in ("issuer_changed","issuer_split") else "source_conflict"
        elif self.hold:
            reason = "dispute_hold"
        elif not processor and (f["checks"] or f["storage"]):
            reason = "processor_invalid"
        elif issue and issue!="issuer_missing":
            reason = issue
        elif not merchant:
            reason = "merchant_missing"
        elif not processor:
            reason = "processor_missing"
        elif not issuer:
            reason = "issuer_missing"
        else:
            reason = "agreed"
        terminal = issuer if reason=="agreed" else None
        if terminal:
            self.published = terminal
        prior = self.prior
        self.prior = terminal
        manual = terminal is None and (self.published is not None or
                    reason not in ("merchant_missing","processor_missing","issuer_missing"))
        result = dict(a,payment=terminal,review=manual,withdraw=prior is not None and terminal!=prior)
        action = ("manual_review" if manual else "read_only" if not terminal else
                  "respect_abort" if terminal=="aborted" else "do_not_resubmit")
        return dict(answer=result,reason=reason,action=action,auto_retry=False,
            sources=dict(merchant=merchant,processor=processor,issuer=issuer),
            processor_reason=core["reason"],locked=self.hold)


def stream(alert,view,policy="v15"):
    worker = {"v15":ThreeWay,"v14":CrossCheck}[policy](alert,view["journal"],view["log"],view["registry"])
    return [dict(slot=f["slot"],seen=f["seen"],**worker.observe(f)) for f in view["frames"]]
