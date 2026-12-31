"""Online observer. No assignment, truth database, wall-clock deadline or future input."""
from .common import FIXED, BACKOFF, POLICIES

TERMINAL = {"committed","aborted"}
ID = ("trace","key","span")
BAD = (TypeError,ValueError,AttributeError,IndexError,KeyError)


def ensure(ok):
    if not ok:
        raise ValueError("incoherent evidence")


def match(row, alert, fields=ID):
    return all(row[k] and row[k]==alert[k] for k in fields)


def journal(alert, rows):
    """A reservation is not a service execution. Never bridge a missing finish with a seal."""
    if not rows:
        return set(), set(), None
    try:
        root = rows[0]
        ensure(root["event"]=="open" and root["pos"]==0 and root["pid"]!=root["receiver"])
        ensure(all(match(r,alert,ID[:2]) and match(r,root,("pid","receiver")) for r in rows))
        registered, done, seal = [], [], None
        for i, r in enumerate(rows[1:],1):
            if i%2 and r["event"]=="dispatch":
                ensure(r["pos"]==len(registered)+1 and r["span"] and r["span"] not in registered)
                ensure(i==1 or rows[i-1]["code"]==14)
                registered.append(r["span"])
            elif i%2==0:
                ensure(r["event"]=="finish" and r["pos"]==len(registered) and r["span"]==registered[-1]
                       and r["code"] in (14,0,1))
                done.append(r["span"])
            else:
                ensure(i==len(rows)-1 and r["event"]=="seal" and r["ids"]==done and
                       r["pos"]==r["total"]==len(done)>0 and r["terminal"]==rows[i-1]["code"])
                seal = len(done)
        ensure(registered[-1]==alert["span"])
        return set(registered), set(done), seal
    except BAD:
        return set(), set(), None


def service(alert, log, registry):
    received, events, refs = set(), set(), set()
    for e in log:
        try:
            if not (match(e,alert,ID[:2]) and match(e,registry,("instance","boot","pid","port"))):
                continue
            if e["event"]=="received" and e["span"]:
                received.add(e["span"])
            if e["span"]==alert["span"] and e["span"] in received:
                events.add(e["event"])
                if e["event"]=="submitted" and e.get("ref"):
                    refs.add(e["ref"])
        except BAD:
            continue
    return received, events, refs


def ledger(alert, book):
    ensure(match(book,alert))
    state = None
    transitions = {(None,"open"):"pending",("pending","accept"):"accepted",
                   ("pending","abort"):"aborted",("accepted","commit"):"committed"}
    clock = -1
    for r in book["trail"]:
        ensure(r["time"]>=clock)
        clock = r["time"]
        if r["event"]!="snapshot":
            state = transitions[state,r["event"]]
        ensure(state and state==r["state"])
    ensure(state==book["state"])
    return state


def review(alert, refs, query, replies):
    # Each check is a live response, not a callback. Retransmission never counts as an extra vote.
    replies_seen = set()
    for r in replies:
        ensure(query and r["query"]==query and match(r,alert,(*ID,"units","currency")))
        ensure(refs=={r["ref"]} and r["id"] and r["seq"]==1 and r["state"] in TERMINAL)
        replies_seen.add((r["id"],r["state"]))
    ensure(len(replies_seen)==1)
    return replies_seen.pop()


class Observer:
    def __init__(self, alert, journal_rows, log, registry, policy):
        ensure(policy in POLICIES)
        self.alert, self.policy = alert, policy
        self.registered, self.finished, self.total = journal(alert, journal_rows)
        self.received, self.events, self.refs = service(alert,log,registry)
        if self.total and not self.received <= self.finished:
            self.total = None
        self.seen = set()
        self.queries = set()
        self.conflict = False
        self.prior = self.ticket = None
        self.processor_conflict = False

    def observe(self, frame):
        a, p = self.alert, self.policy
        r, done, reached = self.registered, self.finished, self.received
        valid, corrupt = [], False
        for book in frame["books"]:
            try:
                valid.append(ledger(a,book))
            except BAD:
                corrupt = True
        terminal = [s for s in valid if s in TERMINAL]
        self.seen.update(terminal)
        self.conflict |= len(self.seen)>1 or corrupt or bool(self.seen and any(s not in TERMINAL for s in valid))
        minimum = len(done | reached | ({a["span"]} if valid else set()))
        if p=="local":
            minimum = len(done)
        if p=="last":
            minimum = len(r | done | reached)
        stage = ("service_done" if "settled" in self.events or ("committed" in valid and not self.refs) else
                 "processing" if "processing" in self.events or valid else
                 "received" if a["span"] in reached else "registered" if a["span"] in r else "unknown")
        if p=="local" and a["span"] not in done:
            stage = "registered" if a["span"] in r else "unknown"
        reply = frame["checks"] if p!="local" else []
        query = frame["query"]
        direct = None
        why = "no_terminal"
        if reply:
            try:
                ensure(query not in self.queries)
                ticket = review(a,self.refs,query,reply)
                if self.ticket and self.ticket!=ticket:
                    self.processor_conflict = True
                ensure(not self.processor_conflict)
                self.ticket = ticket
                direct = ticket[1]
            except BAD:
                self.conflict = True
                why = "review_unverified"
        if query:
            self.queries.add(query)
        if p=="last":
            payment = reply[-1]["state"] if reply else terminal[-1] if terminal else None
            why = "latest_visible"
        elif direct and not corrupt:
            payment, why = direct, "review_verified"
        elif self.conflict:
            payment = None
            if why!="review_unverified":
                why = "conflict"
        elif self.ticket and terminal and terminal[0]!=self.ticket[1]:
            self.conflict = True
            payment, why = None, "conflict"
        elif terminal:
            payment, why = terminal[0], "ledger_verified"
        else:
            payment = None
        manual = self.conflict and payment is None and p!="last"
        withdraw = self.prior is not None and payment!=self.prior
        self.prior = payment
        answer = dict(registered=len(r),finished=len(done),minimum=minimum,total=self.total,
                      retry=True if minimum>=2 else False if self.total else None, stage=stage,
                      payment=payment,review=manual,withdraw=withdraw)
        action = ("manual_review" if manual else "read_only" if payment is None else
                  "do_not_resubmit" if payment=="committed" else "respect_abort")
        return dict(answer=answer,reason=why,action=action,auto_retry=False,
                    basis=dict(received=sorted(reached),paired=sorted(done),
                               books=valid,receipt=self.ticket[0] if direct else None))


def stream(alert, view, policy):
    reader = Observer(alert,view["journal"],view["log"],view["registry"],policy)
    schedule = BACKOFF if policy=="backoff" else (0,) if policy=="first" else FIXED
    out = []
    for f in view["frames"]:
        if f["slot"] in schedule:
            payload = f if policy!="local" else dict(f,checks=[],query=None)
            result = reader.observe(payload)
            out.append(dict(result,slot=f["slot"],seen=f["seen"]))
    return out
