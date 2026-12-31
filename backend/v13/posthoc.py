"""Single-source counterexamples, paired with original clips. Not a second blind score."""
from copy import deepcopy
from collections import Counter
from .common import OUT, FIXED, read, save, digest, require, verify
from .diagnose import Observer
from .guarded import Guarded


def flip(book):
    # Preserve the identity and a legal local transition sequence. No later frames needed.
    r = deepcopy(book)
    head = [s for s in r["trail"] if s["event"] in ("open","snapshot")]
    tail = [("abort","aborted")] if r["state"]=="committed" else [("accept","accepted"),("commit","committed")]
    r["trail"] = head+[dict(event=e,state=s,time=r["trail"][-1]["time"]) for e,s in tail]
    r["state"] = tail[-1][1]
    return r


def run():
    verify(OUT)
    h = OUT/"holdout"
    commit = read(h/"pred/commit.json")
    require(commit["results"]==digest(h/"pred/results.json"),"predictions changed")
    for f,d in read(h/"manifest.json")["files"].items():
        require(digest(h/(f+".json"))==d,"observation drift")
    facts = read(h/"pred/facts.json")
    alerts = read(h/"public.json")
    views = read(h/"tools.json")
    normal, shifted, records = Counter(), Counter(), {}
    def measure(frames):
        orig = Observer(*args,"fixed")
        guarded = Guarded(*args)
        states = []
        for frame in frames:
            x = orig.observe(frame)
            y = guarded.observe(frame)
            require(not x["auto_retry"] and not y["auto_retry"], "unsafe action")
            states.append((x["answer"]["payment"],y["answer"]["payment"]))
        return states
    for k,v in views.items():
        args = alerts[k],v["journal"],v["log"],v["registry"]
        clip = [s for s in v["frames"] if s["slot"] in FIXED]
        f = facts[k]
        truth = f["truth"]
        supported = f["entitled"]["payment"]
        pairs = measure(clip)
        normal["requests"] += 1
        normal["guarded_confirmed"] += int(pairs[-1][1] is not None)
        normal["guarded_extra_final_abstention"] += int(pairs[-1][1] is None and supported is not None)
        normal["guarded_wrong_any"] += int(any(y and y!=truth for x,y in pairs))
        normal["first_read_deferred"] += int(pairs[0][0] is not None and pairs[0][1] is None)
        if len(clip[0]["books"])!=1 or clip[0]["checks"] or not pairs[0][0]:
            continue
        changed = deepcopy(clip)
        changed[0]["books"][0] = flip(clip[0]["books"][0])
        experiment = measure(changed)
        shifted["requests"] += 1
        shifted[f["group"]] += 1
        for index, p in enumerate(("frozen","guarded")):
            seq = [x[index] for x in experiment]
            shifted[p+"_wrong_first"] += int(seq[0] is not None and seq[0]!=truth)
            shifted[p+"_wrong_any"] += int(any(s and s!=truth for s in seq))
            shifted[p+"_unknown_first"] += int(seq[0] is None)
            shifted[p+"_confirmed_final"] += int(seq[-1] is not None and seq[-1]==truth)
        records[k] = dict(group=f["group"],raw_truth=truth,original=pairs,flipped=experiment)
    save(OUT/"posthoc/single-source.json",dict(primary=commit,conditions="only first local terminal inverted",
         columns=["frozen","guarded"],normal=normal,shifted=shifted,records=records))
    print(normal, shifted)


if __name__=="__main__":
    run()
