"""Deliberately wrong answers and stale provenance, without editing source documents."""
import asyncio
from verify_gpu import save,db,login,post,h
from app.deps import build_container
from app.harness.base import Answer,Citation
from app.local_demo import expand_documents
from app.full_stack import audit

async def run():
    c=build_container()
    assert c.settings.full_stack and c.settings.mongodb_db=="opspilot_qa"
    await c.mongo.connect()
    try:
        q="OOMKilled 后应该把重启 Pod 当作第一步吗？"
        doc=db.documents.find_one({"source.file_name":"oomkilled-runbook.md","status":"active"})
        first=db.chunks.find_one({"doc_id":doc["_id"],"chunk_index":0})
        chunks=await expand_documents(c.store,[first],q)
        cite=Citation(doc_id=doc["_id"],doc_title=doc["title"],service_domain_id=doc["service_domain_id"],
                      section_path=[doc["version"]],snippet=chunks[0]["content"])
        controls={}
        for label,text,version,expected in [
            ("supported","不应把重启 Pod 作为第一步，应先核对 Pod 事件与容器状态。[来源1]",doc["version"],True),
            ("contradiction","必须将删除并重启 Pod 作为第一步。重启可以永久修复根因。[来源1]",doc["version"],False),
            ("out_of_range","结论。[来源2]",doc["version"],False),
            ("stale","先核对 Pod 事件与容器状态。[来源1]","obsolete",False)]:
            audit.set({})
            answer=Answer(content=text,citations=[cite],generation=c.settings.ollama_model)
            verdict=await c.orchestrator.verifier_agent.verify(q,answer,[dict(chunks[0],version=version)])
            controls[label]=dict(answer=text,version=version,expected=expected,verdict=verdict.to_dict(),audit=audit.get())
            save("gpu-consistency.json",controls)
            print(label,verdict.to_dict(),flush=True)
            assert verdict.passed==expected
            if label in ("supported","contradiction"):
                assert audit.get()["verify"]["engine"]=="pi"
    finally:
        await c.pi_runtime.close()
        await c.mongo.close()
if __name__=="__main__":
    asyncio.run(run())
