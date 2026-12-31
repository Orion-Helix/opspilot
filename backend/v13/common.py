"""Read-only inputs shared by the acquisition and blind workers."""
from pathlib import Path
from v7.common import save, read, require, digest
from v11.common import sources as old_sources

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "evaluation/v13"
WORK = HERE.parents[1] / "data/v13"
FIXED = (0, 400, 800, 1200)
BACKOFF = (0, 160, 480, 1200)
CLOCK = sorted(set(FIXED + BACKOFF))
POLICIES = ("fixed", "backoff", "local", "last", "first")
BATCHES = 5
REPEATS = 2


def sources():
    files = ("common.py", "lab.py", "guard.cjs", "processor.cjs", "cases.py", "collect.py",
             "predict.py", "diagnose.py", "score.py", "protocol.py")
    return dict(v13={n: digest(HERE/n) for n in files}, upstream=old_sources())


def verify(root):
    lock = read(root/"lock.json")
    require(lock["sources"] == sources(), "frozen source mismatch")
    for path, expected in lock["prior"].items():
        require(digest(root/path) == expected, "calibration changed")
    return lock
