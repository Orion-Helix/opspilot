"""Re-run the graph algorithm over fixed local evidence. No lab changes or arbitrary traces."""
import json,hashlib,uuid,asyncio
from app.api.routes.lab_v2 import gate
from app.api.routes.lab_v3 import Query,ROOT
from pathlib import Path
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Request
from pydantic import BaseModel,ConfigDict,Field
from app.api.deps import require_user
from app.api.routes.lab_v2 import scope
from v4.graph import infer
router=APIRouter(prefix='/demo/v4')
SOURCE=Path(__file__).resolve().parents[3]/'evaluation/v4/cascade-1798554418514502900/observations.jsonl'
class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')
    trace:str=Field(pattern=r'^[0-9a-f]{32}$')
    mode:Literal['normal','missing','mixed']='normal'
def replay(body):
    for r in map(json.loads,SOURCE.read_bytes().splitlines()):
        if r['trace']!=body.trace:continue
        rows=r['spans']
        if body.mode=='missing':rows=rows[1:]
        if body.mode=='mixed':rows[-1]['trace']='unrelated'
        return dict(_id='graph_'+uuid.uuid4().hex,mode=body.mode,trace=body.trace,result=infer(rows),
                    spans=len(rows),source_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),executed=False)
    raise HTTPException(404,'此追踪不在封存记录内')
@router.post('/replay')
async def analyze(body:Input,request:Request,user:dict=Depends(require_user)):
    scope(user)
    result=replay(body)
    c=request.app.state.container
    await c.store.upsert('v4_graph_replays',result)
    await c.session_store.redis.set('lab:v4:last:'+user['id'],result['_id'],ex=120)
    return result

@router.post('/compare')
async def compare(body:Query,user:dict=Depends(require_user)):
    if user.get('service_domain_id'):raise HTTPException(403,'仅限全局工程师')
    if len(body.query.strip())<2:raise HTTPException(422,'请输入问题')
    py=ROOT/'data/v3train/Scripts/python.exe'
    if not py.is_file():raise HTTPException(503,'请先准备本机检索环境')
    async with gate:
        proc=await asyncio.create_subprocess_exec(str(py),'-X','utf8',str(ROOT/'backend/v4/demo.py'),cwd=ROOT,
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
        try:
            buf,_=await asyncio.wait_for(proc.communicate(json.dumps(body.query).encode()),timeout=120)
            if proc.returncode:raise HTTPException(503,'请核对模型权重与 GPU 状态')
            return json.loads(buf)
        except TimeoutError:raise HTTPException(504,'模型加载超时')
        finally:
            if proc.returncode is None:proc.kill();await proc.wait()
