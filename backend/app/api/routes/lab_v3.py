"""V3 endpoints enabled only for the local full stack."""
from pathlib import Path
import asyncio,json,time,uuid
from fastapi import APIRouter,Depends,HTTPException,Request
from pydantic import BaseModel,ConfigDict,Field,field_validator
from app.api.deps import require_user
from app.api.routes.lab_v2 import scope,gate
from app.integrations.triage_v3 import plan,NAMES
router=APIRouter(prefix='/demo/v3')
ROOT=Path(__file__).resolve().parents[4]

class Incident(BaseModel):
    model_config=ConfigDict(extra='forbid')
    targets:list[str]=Field(min_length=1,max_length=4)
    budget:int=Field(default=6,ge=2,le=7,strict=True)
    @field_validator('targets')
    @classmethod
    def known(cls,v):
        if len(set(v))!=len(v) or any(x not in NAMES for x in v):raise ValueError('unknown or repeated target')
        return v
class Query(BaseModel):
    model_config=ConfigDict(extra='forbid')
    query:str=Field(min_length=2,max_length=180)
@router.post('/plan')
async def triage(body:Incident,request:Request,user:dict=Depends(require_user)):
    scope(user)
    c=request.app.state.container
    async with gate:
        results=[]
        start=time.monotonic()
        for target in body.targets:
            results.append(await plan(c.pi_runtime,target,body.budget))
        result=dict(_id='incident_'+uuid.uuid4().hex,results=results,executed=False,
            checked=all(r['checked'] for r in results),elapsed_ms=round((time.monotonic()-start)*1000))
        await c.store.upsert('v3_incidents',result)
        await c.session_store.redis.set('lab:v3:last:'+user['id'],result['_id'],ex=120)
        return result

@router.post('/compare')
async def compare(body:Query,user:dict=Depends(require_user)):
    if user.get('service_domain_id'):raise HTTPException(403,'对照语料仅限全局用户')
    if len(body.query.strip())<2:raise HTTPException(422,'请输入查询')
    py=ROOT/'data/v3train/Scripts/python.exe'
    if not py.is_file():raise HTTPException(503,'训练环境未安装')
    async with gate:
        p=await asyncio.create_subprocess_exec(str(py),'-X','utf8',str(ROOT/'backend/v3/query.py'),cwd=ROOT,
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
        try:
            buf,_=await asyncio.wait_for(p.communicate(json.dumps(body.query).encode()),timeout=90)
            if p.returncode:raise HTTPException(503,'权重或 GPU 不可用，请执行本机检查')
            return json.loads(buf)
        finally:
            if p.returncode is None:p.kill();await p.wait()
