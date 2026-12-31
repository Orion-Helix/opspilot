"""Immutable protocol metadata shared by capture and evaluation."""
from pathlib import Path
from v7.common import read,save,require,digest
from v10.common import sources as prior_sources
HERE=Path(__file__).resolve().parent
OUT=HERE.parent/'evaluation/v11'
POLICIES=('joint','sealed_only','local_only','once')
CHECKS=(0,100,240)
WALL_MS=5  # cross-process wall timestamps only, same allowance as V10


def sources():
    local=('common.py','vault.cjs','checkout.cjs','lab.py','collect.py','diagnose.py',
           'predict.py','protocol.py','score.py')
    return dict(local={n:digest(HERE/n) for n in local},upstream=prior_sources())


def verify(root):
    lock=read(root/'lock.json')
    require(lock['sources']==sources(),'source drift')
    for n,h in lock['prior'].items():require(digest(root/n)==h,'calibration drift')
    return lock
