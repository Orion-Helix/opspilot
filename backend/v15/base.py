"""Shared V15 immutable experiment metadata."""
from pathlib import Path
from v7.common import read, save, digest, require
from v14.base import sources as upstream

HERE = Path(__file__).resolve().parent
OUT = HERE.parent/"evaluation/v15"
WORK = HERE.parents[1]/"data/v15"
POLICIES = ("v14","v15")
SLOTS = (0,160,480,950)
AUDIT = 1350
BATCHES = 5
REPEATS = 2


def sources():
    files = ("base.py","transport.py","issuer.cjs","cases.py","engine.py","run.py","score.py")
    return dict(files={f:digest(HERE/f) for f in files},upstream=upstream())


def verify(root=OUT):
    lock = read(root/"lock.json")
    require(lock["sources"]==sources(),"protocol source drift")
    for path,sha in lock["prior"].items():
        require(digest(root/path)==sha,"calibration drift")
    return lock
