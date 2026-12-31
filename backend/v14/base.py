"""V14 isolation boundaries and pinned protocol inputs."""
from pathlib import Path
from v7.common import read, save, require, digest
from v13.common import sources as prior
HERE = Path(__file__).resolve().parent
OUT = HERE.parent/"evaluation/v14"
WORK = HERE.parents[1]/"data/v14"
POLICIES = ("guarded", "crosscheck")
SLOTS = (0, 160, 480, 950)
BATCHES = 5
REPEATS = 2


def sources():
    names = ["base.py", "transport.py", "cases.py", "engine.py", "run.py", "score.py",
             "../v13/guarded.py", "../v11/lab.py"]
    return dict(files={name:digest(HERE/name) for name in names}, upstream=prior())


def verify(root):
    lock = read(root/"lock.json")
    require(lock["sources"]==sources(), "frozen source drift")
    for file,h in lock["prior"].items():
        require(digest(root/file)==h, "calibration changed")
    return lock
