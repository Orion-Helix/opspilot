"""Public instrument observations and separate, counterfactual asynchronous timings."""
from collections import Counter
from decimal import Decimal,ROUND_HALF_UP
from io import BytesIO
from math import ceil
from zipfile import ZipFile
from v16.engine import time_gate
from .inputs import source,record,require


def p95(values):
    return sorted(values)[ceil(len(values)*.95)-1]


def asynchronous(offsets):
    # PTPd adjustments used as perturbations. No pairing with actual financial events.
    cases={}
    for name,operation,transit in (("early",20_000,15_000),("edge",98_000,2_000),
                                 ("wire",90_000,11_000),("settlement",101_000,1_000)):
        totals=Counter()
        for shift in offsets:
            send=1_000_000
            generated=send+operation
            arrival=generated+transit
            cut=send+100_000
            remote=generated+shift
            visible=arrival<=cut
            claimed=remote<=cut
            c=dict(receive=arrival,query="observe",generated=remote,low=shift-1,high=shift+1,
                   calibrated=send-50,boot="same",sample_boot="same")
            state=time_gate(c,send,cut,max(cut,arrival)+200,"observe")
            require((state=="ok")==visible and state in ("late","ok"),"stop: timing discrepancy")
            totals.update(n=1,visible=int(visible),rejected=int(state!="ok"),
                          naive_early=int(claimed and not visible),naive_missed=int(visible and not claimed))
        cases[name]=dict(totals,operation_us=operation,transit_us=transit,
                         wait_us=max(0,100_000-operation-transit))
    return cases


def analyse():
    measures=[]
    pps=[]
    excluded=0
    unknown=0
    captures=[]
    with ZipFile(BytesIO(source("ptp.zip"))) as z:
        for path in sorted(z.namelist()):
            if path.endswith(".log"):
                # Exclude startup, partial and concatenated lines rather than guessing timestamps.
                rows=[r.split(",") for r in z.read(path).decode("utf-8-sig").splitlines()]
                require(rows[0][4].strip()=="Offset From Master","unexpected PTPd schema")
                take=[]
                for row in rows[1:]:
                    if len(row)!=17 or row[1].strip()!="slv":
                        excluded+=1
                        continue
                    us=int((Decimal(row[4])*1_000_000).to_integral_value(rounding=ROUND_HALF_UP))
                    take.append(us)
                captures.append(dict(id=len(captures)+1,n=len(take),excluded=len(rows)-1-len(take),
                    abs_p95_us=p95(list(map(abs,take))),min_us=min(take),max_us=max(take),
                    reset_log="reset" in path.lower()))
                measures.extend(take)
            elif "Oscilloscope" in path and path.endswith(".txt"):
                values=[]
                for r in z.read(path).decode("utf-8-sig").splitlines():
                    raw=r.split(",")[-1]
                    if raw=="null":
                        unknown+=1
                    else:
                        v=Decimal(raw)
                        require(v.is_finite(),"PPS value")
                        values.append(v)
                pps.extend(values)
    require(len(captures)==8 and len(pps)+unknown==3600,"coverage")
    return dict(physical_dataset="10.5281/zenodo.14230741",ptpd=len(measures),excluded=excluded,
                abs_p95_us=p95(list(map(abs,measures))),over_100ms=sum(abs(m)>100000 for m in measures),
                pps=len(pps),pps_missing=unknown,pps_positive=sum(v>0 for v in pps),
                pps_negative=sum(v<0 for v in pps),logs=captures,
                synthetic=asynchronous(measures),production_traces=0)


if __name__=="__main__":
    summary=analyse()
    record("clock.json",summary)
    print({k:v for k,v in summary.items() if k!="logs"})
