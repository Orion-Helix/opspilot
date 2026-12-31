"""Deterministic toy events for protocol tests. No storage or network I/O."""
from copy import deepcopy


def scenarios():
    """Yield twenty in-memory examples with a single span and four observations."""
    for case in range(20):
        truth = "committed" if case % 2 == 0 else "aborted"
        link = dict(key=f"demo-{case}", trace=f"example-{case}", span="operation-1")
        amount = case + 1
        bound = dict(link, currency="TEST", units=amount)
        alert = dict(bound, mandate="test-only")
        registry = dict(instance="local", boot="boot-1", pid=2, port=8000)
        events = [dict(link, **registry, event=event, ref="example-ref")
                  for event in ("received", "submitted", "settled")]
        scope = dict(link, pid=1, receiver=2)
        journal = [dict(scope, event="open", pos=0),
                   dict(scope, event="dispatch", pos=1),
                   dict(scope, event="finish", pos=1, code=0),
                   dict(scope, event="seal", pos=1, ids=[link["span"]], total=1, terminal=0)]
        trail = [dict(event="open", state="pending", time=0)]
        if truth == "committed":
            trail.extend([dict(event="accept", state="accepted", time=1),
                          dict(event="commit", state=truth, time=2)])
        else:
            trail.append(dict(event="abort", state=truth, time=1))
        order = dict(bound, ref="example-ref")
        ticket = dict(order, seq=1, id="test-ticket", state=truth)
        delta = amount if truth == "committed" else 0
        frames = []
        for i in range(4):
            query = f"demo-{case}-{i}"
            frames.append(dict(
                query=query, slot=i, seen=i,
                books=[dict(link, trail=deepcopy(trail), state=truth)],
                checks=[dict(ticket, query=query)],
                storage=dict(order=order.copy(), entry=ticket["id"], ticket=ticket.copy(), query=query),
                statements=[dict(bound, query=query, id="test-note", code=alert["mandate"],
                                 state=truth, debit=-delta, credit=delta)]))
        yield alert, dict(journal=journal, log=events, registry=registry, frames=frames), truth
