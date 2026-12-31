"""V7 file format and immutable protocol."""
import json
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent/'evaluation/v7'
POLICIES = ('payment_first','route_first','v6_rule','v6_extract','grpc_rule')


def require(condition, why):
    if not condition:
        raise ValueError(why)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    content = json.dumps(data,ensure_ascii=False,sort_keys=True,indent=1,allow_nan=False).encode()
    if path.exists():
        require(content==path.read_bytes(),'immutable: '+str(path))
    else:
        with path.open('xb') as fp:
            fp.write(content)


def sources():
    files = ['prepare.py','lab.py','checkout.cjs','logger.cjs','package.json','package-lock.json',
             'common.py','collect.py','diagnosis.py','predict.py','score.py','protocol.py']
    return {name:digest(HERE/name) for name in files}


def verify_lock(root):
    lock = read(root/'lock.json')
    require(lock['files']==sources(),'changed V7 code')
    require(lock['v6']==digest(HERE.parent/'evaluation/v6/lock.json'),'changed V6 protocol')
    for rel,h in lock['prior'].items():
        require(digest(root/rel)==h,'prior batch drift')
    return lock
