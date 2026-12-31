"""Read-only upstream snapshots. Only opt-in acquisition performs network I/O."""
from pathlib import Path
from hashlib import sha256
import json

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
WORK=ROOT/"data/v17"
OUT=HERE.parent/"evaluation/v17"
SOURCES={
    "GY2020.xlsx":("https://eiti.gy/wp-content/uploads/2023/11/opendatafile-gyeitify2020iareport-1.xlsx",
        "4f0aabcae16d8182ca5ff9930c8ae0a9843c661e88a0eda2dfdbc2936091b899"),
    "GY2021.xlsx":("https://eiti.gy/wp-content/uploads/2024/05/opendatafile-read-only-gyeitify2021iareport-1.xlsx",
        "1d40225f339be0d197dcf913cffb549eb34c5575efc8bcecf2c9319d190eb44b"),
    "ptp.zip":("https://zenodo.org/records/14230741/files/Clock%20Synchronization%20Accuracy%20over%20Mobile%20Networks.zip?download=1",
        "76cf0da2b1d64f5b77d3e90a06b4c9f848d6d999243314bdbc8d886385d82a93")
}


def require(value,reason):
    if not value:
        raise ValueError(reason)


def source(name,download=False):
    url,expected=SOURCES[name]
    file=WORK/name
    if not file.exists() and download:
        from urllib.request import urlopen
        with urlopen(url,timeout=120) as response:
            data=response.read(64_000_001)
        require(sha256(data).hexdigest()==expected,"upstream version changed")
        WORK.mkdir(exist_ok=True,parents=True)
        with file.open("xb") as fp:
            fp.write(data)
    data=file.read_bytes()
    require(sha256(data).hexdigest()==expected,"snapshot mismatch")
    return data


def read(name):
    return json.loads((OUT/name).read_bytes())


def record(name,obj):
    p=OUT/name
    body=json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    if p.exists():
        require(p.read_bytes()==body,"replay mismatch: "+name)
        return
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("xb") as f:
        f.write(body)


if __name__=="__main__":
    for name in SOURCES:
        print(name,len(source(name,download=True)),"bytes verified")
