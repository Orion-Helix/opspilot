"""Two public IA workbooks. Remove names, identifiers, narratives and amounts before export."""
from collections import Counter
from decimal import Decimal as D, ROUND_HALF_UP
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import re
from .inputs import source,record,require


def unit(v):
    return v.quantize(D(1),rounding=ROUND_HALF_UP)


def equal(delta):
    return D(delta).quantize(D("0.01"),rounding=ROUND_HALF_UP)==0


def number(x):
    if x in (None,"","-"):
        return None
    n=D(x)
    require(n.is_finite(),"nonfinite value")
    return n


def normalize(value):
    return re.sub("[^a-z0-9]","",value.lower().replace("limited","ltd"))


def tabs(year):
    # No macros, external links or formula execution. Use only published cached cells.
    with ZipFile(BytesIO(source(f"GY{year}.xlsx"))) as z:
        shared=[''.join(s.itertext()) for s in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        rel={r.get("Id"):r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        pages=ET.fromstring(z.read("xl/workbook.xml")).findall(".//{*}sheet")
        count,summary=(16,20) if year==2020 else (29,33)
        selected={}
        for j in [*range(1,count+1),summary]:
            page=pages[j]
            require(page.get("state") not in ("hidden","veryHidden"),"hidden worksheet")
            sheet="xl/"+rel[next(v for k,v in page.items() if k.endswith("}id"))]
            table={}
            with z.open(sheet) as fd:
                for _,row in ET.iterparse(fd,events=("end",)):
                    if not row.tag.endswith("}row"):
                        continue
                    n=int(row.get("r"))
                    if n>80:
                        break
                    cells={}
                    for c in row:
                        raw=c.findtext("{*}v")
                        if raw:
                            cells[c.get("r").rstrip("0123456789")]=shared[int(raw)] if c.get("t")=="s" else raw
                    table[n]=cells
                    row.clear()
            selected[j]=table
    return selected.pop(summary),selected


def classify(values,variance,sign):
    # Input order: company original/adjusted delta/final and agency original/delta/final.
    c,dc,fc,g,dg,fg=values
    adjusted=bool(dc or dg)
    before="unknown" if c is None or g is None else "match" if equal(c-g) else "different"
    after="unknown" if fc is None or fg is None else "match" if equal(fc-fg) else "different"
    # Blank numeric operands can contribute zero to a worksheet's arithmetic.
    # They never establish an actual declaration, a payment, or a human approval.
    missing=after=="unknown" or variance is None
    error=not missing and (not equal((c or 0)+(dc or 0)-fc)
        or not equal((g or 0)+(dg or 0)-fg) or not equal(sign*(fc-fg)-variance))
    label=("incomplete" if missing else "arithmetic" if error else
           "new_gap" if before=="match" and after=="different" else "residual" if after=="different"
           else "unilateral" if before=="unknown" else "resolved" if before=="different"
           else "adjusted" if adjusted else "matched")
    return dict(initial=before,final=after,result=label,company_adjusted=bool(dc),agency_adjusted=bool(dg))


def year_data(year):
    summary,pages=tabs(year)
    older=year==2020
    sign=1 if older else -1
    cols="EFGIJK" if older else "HIJDEF"
    last=66 if older else 80
    subcols="EHKFILM" if older else "IJKEFGN"
    title="D" if older else "C"
    upper=27 if older else 42
    rows=[]
    counts=Counter(sheets=len(pages))
    seen=set()
    for j,tab in pages.items():
        require(tab[5].get("E" if older else "D")==("Per Company" if older else "Reported by government")
                and tab[5].get("I" if older else "H")==("Per Government" if older else "Reported by company"),
                "unrecognized headers")
        name=normalize(tab[3 if older else 2]["E"])
        matches=[r for i,r in summary.items() if 12<=i<=upper and normalize(r.get(title,""))==name]
        require(name and name not in seen,"nonunique subject")
        seen.add(name)
        subtotal=[D(0)]*7
        available=0
        for i,x in tab.items():
            if not 8<=i<last or not x.get("B","")[:1].isdigit() or "C" not in x:
                continue
            available+=1
            values=[number(x.get(k)) for k in cols+"M"]
            for q,v in enumerate(values):
                subtotal[q]+=v or 0
            counts["lines"]+=1
            if not any(values):
                counts["empty_or_zero"]+=1
                continue
            sig=classify(values[:6],values[6],sign)
            # Retain a non-identifying case reference only. No cross-year identity joins.
            key=sha256(f"v17.{year}.{j}.{i}".encode()).hexdigest()[:16]
            row=dict(ref=key,year=year,**sig)
            row["annotated"]=bool(x.get("N","").strip()) if older else any(number(x.get(k)) for k in "OPQ")
            rows.append(row)
            counts["active"]+=1
            counts[sig["result"]]+=1
            counts["adjustments"]+=int(sig["company_adjusted"] or sig["agency_adjusted"])
            counts["initial_missing"]+=int(sig["initial"]=="unknown")
            counts["initial_gap"]+=int(sig["initial"]=="different")
            counts["comment_or_category"]+=int(row["annotated"])
            counts["final_missing"]+=int(sig["final"]=="unknown")
            counts["final_gap"]+=int(sig["final"]=="different")
        require(available==(48 if older else 45),"unexpected detail count")
        annual=[number(tab[last].get(k)) for k in cols+"M"]
        counts["sum_match" if all(x is not None and equal(x-y) for x,y in zip(annual,subtotal))
               else "sum_review"]+=1
        if len(matches)!=1:
            counts["unlinked"]+=1
        else:
            summary_row=[number(matches[0].get(k)) for k in subcols]
            comparable=[(x,y) for x,y in zip(annual,summary_row) if x is not None and y is not None]
            counts["summary_fields"]+=len(comparable)
            failed=sum(unit(x)!=unit(y) for x,y in comparable)
            counts["summary_fields_differ"]+=failed
            counts["summary_disagree" if failed else "summary_incomplete" if len(comparable)<7
                   else "summary_ok"]+=1
    require(len(rows)==counts["active"] and len({r["ref"] for r in rows})==len(rows),"coverage")
    return dict(counts),sorted(rows,key=lambda r:r["ref"])


def analyse():
    results={}
    cases=[]
    for year in (2020,2021):
        stats,rows=year_data(year)
        results[str(year)]=stats
        cases.extend(rows)
    return dict(years=results,items=cases)


if __name__=="__main__":
    out=analyse()
    print(out["years"])
    record("reconciliation.json",out)
