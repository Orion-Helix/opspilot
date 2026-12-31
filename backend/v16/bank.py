"""Read only the pinned public workbook, never mount it or emit individual records."""
import argparse
from collections import Counter
from datetime import datetime,date,timedelta
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
WORK=ROOT/"data/v16"
OUT=HERE.parent/"evaluation/v16"
SOURCE=WORK/"MoneyData.xlsx"
SHA="716eaf9ad4a3cf60dc9c9c8a20ed9a917c545a1b5f139f40ed91d2104faa3ff7"


def cents(value):
    n=Decimal(value)*100
    rounded=n.to_integral_value(rounding=ROUND_HALF_UP)
    if abs(rounded-n)>Decimal("0.00001"):
        raise ValueError("fractional minor unit")
    return int(rounded)


def transactions(path):
    data=path.read_bytes()
    if sha256(data).hexdigest()!=SHA:
        raise ValueError("unexpected workbook")
    with ZipFile(BytesIO(data)) as z:
        strings=[''.join(el.itertext()) for el in ET.fromstring(z.read('xl/sharedStrings.xml'))]
        rows=ET.fromstring(z.read('xl/worksheets/sheet1.xml')).findall('.//{*}row')
        for row in rows[1:]:
            selected={e.get("r")[0]:e.findtext("{*}v") for e in row
                      if e.get("r")[0] in "ABEFG" and e.findtext("{*}v") is not None}
            if not selected:
                continue
            raw=selected["B"]
            cell=next(e for e in row if e.get("r").startswith("B"))
            serial=cell.get("t")!="s"
            day=(date(1899,12,30)+timedelta(days=int(raw)) if serial
                 else datetime.strptime(strings[int(raw)],"%d/%m/%Y").date())
            d,c,b=(cents(selected.get(k,"0")) for k in "EFG")
            if min(d,c)<0 or bool(d)==bool(c):
                raise ValueError("invalid direction")
            yield int(selected["A"]),day,c-d,b,serial


def reconcile(rows):
    # File is in descending statement order. Never sort within a day by amount.
    keys=Counter()
    outcomes=Counter()
    swapped=[]
    for pos,(num,day,movement,balance,serial) in enumerate(rows):
        if num!=pos+1:
            raise ValueError("order or completeness")
        # Audit a possible locale inversion separately. Never repair or resort the source.
        swapped.append(day.replace(day=day.month,month=day.day) if serial and day.day<=12 else day)
        keys[(day,movement)]+=1
        outcomes["debits" if movement<0 else "credits"]+=1
        if pos==len(rows)-1:
            outcomes["opening_unknown"]+=1
        elif rows[pos+1][3]+movement!=balance:
            outcomes["difference"]+=1
        else:
            outcomes["balanced"]+=1
    return dict(rows=len(rows),first_day=str(rows[-1][1]),last_day=str(rows[0][1]),
                serial_dates=sum(x[4] for x in rows),
                date_reversals=sum(a[1]<b[1] for a,b in zip(rows,rows[1:])),
                swapped_reversals=sum(a<b for a,b in zip(swapped,swapped[1:])),
                ambiguous_groups=sum(n>1 for n in keys.values()),
                ambiguous_rows=sum(n for n in keys.values() if n>1),
                difference=outcomes["difference"],**{k:v for k,v in outcomes.items() if k!="difference"})


def run(source):
    rows=list(transactions(source))
    stats=reconcile(rows)
    if sha256(source.read_bytes()).hexdigest()!=SHA:
        raise ValueError("changed source")
    return dict(doi="10.17632/dnxtg6n4rv.1",version=1,sha256=SHA,
                independent_operators=1,linked_triads=0,review_labels=0,**stats)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--source",type=Path,default=SOURCE)
    args=parser.parse_args()
    results=run(args.source)
    file=OUT/"bank.json"
    if file.exists():
        if json.loads(file.read_bytes())!=results:
            raise ValueError("statement drift")
    else:
        OUT.mkdir(exist_ok=True,parents=True)
        with file.open("x",encoding="utf8") as fp:
            json.dump(results,fp,indent=2)
    print(results)
