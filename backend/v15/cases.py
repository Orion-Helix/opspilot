"""Acquisition assignments and independent annotations, not imported by the observers."""
from copy import deepcopy
from secrets import randbelow
from .base import require

# Columns: actual clearing outcome, channels initially corrupted (merchant, processor,
# issuer view), availability after the delivery barrier in ms, exceptional read.
A = (0,0,0)
C, X = "committed","aborted"
GROUPS = {
    "common": {
        "false_commit":(X,"P",A,""), "false_abort":(C,"P",A,""),
        "false_pair":(X,"MP",A,""), "opposite_pair":(C,"MP",A,""),
        "wrong_wait":(X,"P",(0,0,300),""), "false_pair_late":(C,"MP",(0,0,710),""),
        "issuer_and_processor":(X,"PI",A,""), "common_no_statement":(X,"P",(0,0,None),""),
    },
    "conflict":{
        "merchant_error":(C,"M",A,""), "issuer_error":(X,"I",A,""),
        "issuer_and_merchant":(C,"MI",A,""), "receipt_split":(X,"",A,"split"),
        "ledger_flip":(C,"",A,"db_flip"), "statement_split":(C,"",A,"two"),
        "late_dispute":(X,"",A,"late_flip"), "persistent_hold":(C,"",A,"corrected"),
    },
    "missing":{
        "no_merchant":(C,"",(None,0,0),""), "no_processor":(X,"",(0,None,0),""),
        "no_issuer":(C,"",(0,0,None),""), "issuer_only":(X,"",(None,None,0),""),
        "empty":(C,"",(None,None,None),""), "no_posting":(X,"",A,"no_db"),
        "no_mapping":(C,"",A,"no_ref"), "post_loss":(C,"",A,"loss"),
    },
    "late":{
        "late_merchant":(C,"",(315,0,0),""), "late_processor":(X,"",(0,660,0),""),
        "late_issuer":(C,"",(0,0,300),""), "staggered":(X,"",(85,320,710),""),
        "at_160":(C,"",(0,0,160),""), "at_480":(X,"",(0,480,85),""),
        "after_window":(C,"",(0,0,1150),""), "rejoin":(C,"",A,"gap"),
    },
    "integrity":{
        "clean_commit":(C,"",A,""), "clean_abort":(X,"",A,""),
        "duplicate":(C,"",A,"copy"), "out_of_order":(X,"",A,"old_new"),
        "stale_statement":(C,"",A,"stale"), "same_query":(X,"",A,"replay"),
        "wrong_account":(C,"",A,"foreign"), "wrong_value":(X,"",A,"amount"),
    }
}
ALL = {n:(g,*spec) for g,scene in GROUPS.items() for n,spec in scene.items()}
NEW = {"false_pair_late","issuer_and_processor","persistent_hold","issuer_and_merchant",
       "post_loss","at_480","staggered","same_query","wrong_account","wrong_value"}


def flip(state):
    return X if state==C else C


def plan(n):
    group,truth,corrupt,delays,edit = ALL[n]
    return dict(name=n,group=group,edit=edit,corrupt=corrupt,delays=delays,
        funds=10+randbelow(70) if truth==C else randbelow(10),
        merchant=flip(truth) if "M" in corrupt else truth,
        processor=flip(truth) if "P" in corrupt else truth,duplicate=edit=="copy",
        retry=bool(randbelow(2)),unsealed=bool(randbelow(2)))


def invert_statement(s):
    value = s["units"] if s["state"]==X else 0
    return dict(s,state=flip(s["state"]),credit=value,debit=-value)


def project(k,r,p,batch,other):
    a,edit = r["alert"],p["edit"]
    key = a["key"]
    alert = dict(a,mandate=batch["mandates"][key])
    frames = []
    for i,f in enumerate(batch["frames"][:-1]):
        m,proc,issuer = f["visible"][k]
        q = f["query"]
        books = [f["books"][key]] if m else []
        checks = [dict(f["processor"]["rows"][key]["ticket"],query=q)] if proc else []
        sql = dict(f["database"][key],query=q) if proc else None
        statements = [f["issuer"]["rows"][key]] if issuer else []
        if "I" in p["corrupt"] or (edit=="late_flip" and i>=2) or (edit=="corrected" and i==1):
            statements = [invert_statement(x) for x in statements]
        if edit=="split":
            checks.append(dict(checks[0],state=flip(checks[0]["state"])))
        if edit=="db_flip":
            sql["ticket"] = dict(sql["ticket"],state=flip(sql["ticket"]["state"]))
        if edit=="two":
            statements.append(invert_statement(statements[0]))
        if edit=="no_db":
            sql = None
        if (edit=="gap" and i==2) or (edit=="loss" and i>=1):
            statements = []
        if edit=="copy":
            checks *= 2
            statements *= 2
        if edit=="old_new" and i:
            statements = [frames[0]["statements"][0],*statements]
            checks += [frames[0]["checks"][0]]
        if edit=="stale" and i:
            statements = frames[0]["statements"]
        if edit=="replay" and i:
            q = frames[0]["query"]
            checks,sql,statements = (frames[0][n] for n in ("checks","storage","statements"))
        if edit=="foreign":
            statements = [dict(statements[0],code=other)]
        if edit=="amount":
            statements = [dict(statements[0],units=a["units"]+1)]
        frames.append(dict(query=q,slot=f["slot"],seen=round(f["cut_ns"]/1e6,3),
            returned=round(f["end_ns"]/1e6,3),books=books,checks=checks,storage=sql,statements=statements))
    logs = [e for e in r["log"] if edit!="no_ref" or e["event"]!="submitted"]
    return alert,dict(log=logs,registry=r["registry"],journal=r["journal"][:-1] if p["unsealed"]
                      else r["journal"],frames=frames)


def entitlement(k,p,batch):
    # Independently reconstruct eligibility from the publication timestamps, not the views
    # supplied to the model. Disagreement in valid, opposing terminals requires manual release.
    _,truth,corrupt,_,edit = ALL[p["name"]]
    result = []
    for i,f in enumerate(batch["frames"][:-1]):
        observed = all(ns is not None and ns<=f["cut_ns"] for ns in batch["releases"][k])
        invalid = (edit in {"split","db_flip","two","no_db","no_ref","foreign","amount"} or
                   (i>=1 and edit in {"corrected","loss","stale","replay"}) or
                   (edit=="gap" and i==2) or (edit=="late_flip" and i>=2))
        result.append(truth if observed and not corrupt and not invalid else None)
    return result
