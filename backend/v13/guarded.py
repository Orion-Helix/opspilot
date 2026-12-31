"""Post-hoc candidate for human-facing results. This does not edit the frozen observer."""
from .diagnose import Observer


class Guarded:
    """A sole local terminal needs either an independent review or a matching service completion.

    The V13 guard emits 'settled' only on successful charge+commit. This condition is
    specific to V13 and must not be inferred from similarly named V10/11 events.
    """
    def __init__(self, alert, journal, log, registry):
        self.observer = Observer(alert, journal, log, registry, "fixed")
        self.published = None

    def observe(self, frame):
        r = self.observer.observe(frame)
        a = r["answer"]
        if r["reason"]=="ledger_verified" and not (
                a["payment"]=="committed" and "settled" in self.observer.events and not self.observer.refs):
            a.update(payment=None,review=True)
            r.update(reason="needs_corroboration",action="manual_review")
        a["withdraw"] = self.published is not None and self.published!=a["payment"]
        self.published = a["payment"]
        return r
