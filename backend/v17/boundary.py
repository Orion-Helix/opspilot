"""Isolated, synthetic signed controls. Known wrong evidence never enters the trial."""
from collections import Counter
from .inputs import record,require
from .exercise import build,templates
from .field import verify
from v16.engine import replay


def boundary():
    stats=Counter()
    for sample in templates():
        for scenario in ("normal","wrong","all_four"):
            policy,bundle=build(sample,scenario,limit=1)
            evidence=verify(policy,bundle,150)
            first=replay(bundle["doc"])[0]
            action=evidence["history"][0]["action"]
            require(first["action"]==action and not evidence["writeback"],"response mismatch")
            status="hold" if not first["answer"] else "correct" if first["answer"]==sample[2] else "wrong"
            stats[scenario+"_"+status]+=1
            # Stop this case on the first decision. No subsequent approval or action is sent.
        for scenario,expected in [("cutoff","OOOO"),("after","--OO"),("offset","OOOO"),
                                  ("future","----"),("past","----"),("reboot","----")]:
            policy,bundle=build(sample,scenario)
            result=verify(policy,bundle,150)
            actual="".join("O" if r["action"]=="observe" else "-" for r in result["history"])
            require(actual==expected,"stop: timing regression")
            for point in result["time_ranges"]:
                require(all(n>=0 for n in point["generation_us"]+point["transit_us"]),"range")
                if scenario=="after" and point["seq"]<=2:
                    require(point["source"]!="archive","late record leaked")
            stats[scenario+"_paths"]+=1
    return dict(synthetic=True,controls=stats)


if __name__=="__main__":
    output=boundary()
    record("boundary.json",output)
    print(output)
