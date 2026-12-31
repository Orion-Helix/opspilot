"""Sealed V10 inputs and checks. No assignment imports."""
from pathlib import Path
from v7.common import read,save,require,digest
HERE=Path(__file__).resolve().parent
OUT=HERE.parent/'evaluation/v10'
POLICIES=('verified','logs_only','without_ledger')
TOLERANCE=5


def sources():
    names=('common.py','checkout.cjs','guard.cjs','logger.cjs','ledger.py','lab.py',
           'collect.py','diagnose.py','predict.py','protocol.py','score.py',
           '../v9/lab.py','../v9/guard.cjs','../v9/logger.cjs','../v8/lab.py','../v8/guard.cjs',
           '../v7/lab.py','../v7/prepare.py','../v7/common.py','../v7/logger.cjs',
           '../v7/package.json','../v7/package-lock.json')
    return {n:digest(HERE/n) for n in names}


def verify(root):
    lock=read(root/'lock.json')
    require(lock['sources']==sources(),'source drift')
    for n,h in lock['prior'].items():require(digest(root/n)==h,'prior drift')
    return lock
