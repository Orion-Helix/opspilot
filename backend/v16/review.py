"""Read-only local adapter for a separately authenticated, redacted evidence export."""
from hashlib import sha256
import json
from pathlib import Path
import argparse
from .engine import replay,fingerprint


def unique(items):
    if len(dict(items))!=len(items):
        raise ValueError("duplicate key")
    return dict(items)


def check_file(path,pin):
    # Pin must be supplied independently by the operator of the review archive.
    # This is a file integrity check, not identity verification.
    if path.stat().st_size>8*1024*1024:
        raise ValueError("size")
    blob=path.read_bytes()
    if sha256(blob).hexdigest()!=pin:
        raise ValueError("manifest")
    case=json.loads(blob,object_pairs_hook=unique)
    if set(case)!={"header","rows"}:
        raise ValueError("unexpected fields")
    header=case["header"]
    if not all(isinstance(x,str) and x.strip() for x in header["roles"]):
        raise ValueError("staff")
    if any(v not in ("reviewer","approver") for v in header["roles"].values()):
        raise ValueError("role")
    result=replay(case)
    if path.read_bytes()!=blob:
        raise ValueError("input changed")
    # Never echo identifiers, account data or names. The review platform owns sign-off.
    view=[{k:s[k] for k in ("seq","answer","reason","review","action","withdraw","auto_retry")} for s in result]
    return dict(advisory_only=True,writeback=False,rows=view)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("file",type=Path)
    parser.add_argument("--pin",required=True)
    args=parser.parse_args()
    try:
        print(json.dumps(check_file(args.file,args.pin)))
    except (OSError,AttributeError,ValueError,TypeError,KeyError,IndexError,StopIteration,RecursionError,OverflowError):
        raise SystemExit("Rejected: incomplete, changed or invalid input. No decision. Refer for manual review.") from None


if __name__=="__main__":
    main()
