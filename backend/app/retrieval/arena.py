"""Isolated benchmark corpus. Never use query text, grouping or labels as document metadata."""
from pathlib import Path
import hashlib,math,time
from app.retrieval.bm25 import BM25Index
from app.retrieval.vector_store import MemoryVectorStore
from app.full_stack import rank, audit

SOURCE=Path(__file__).resolve().parents[2]/"bench/v2/cards.psv"
def dataset():
    docs,questions=[],[]
    for line in SOURCE.read_text(encoding="utf8").splitlines():
        if line.startswith("# "):
            group=line[2:]
            continue
        if not line: continue
        title,body,*qs=line.split("|")
        assert len(qs)==3
        uid="D%03d"%(len(docs)+1)
        docs.append(dict(_id=uid,doc_id=uid,doc_title=title,content=title+"。"+body,section_title="排查",chunk_index=0,version="2.0"))
        for kind,q in zip(("term","symptom","en"),qs):
            questions.append(dict(id=uid+"-"+kind,kind=kind,domain=group,query=q,target=uid))
    assert len(docs)==len({r["content"] for r in docs})==100
    assert len(questions)==len({r["query"].casefold() for r in questions})==300
    return docs,questions

def rank_metrics(order,target):
    r=order.index(target)+1 if target in order[:10] else 0
    return dict(rank=r,hit1=int(r==1),recall5=int(0<r<=5),mrr10=1/r if r else 0,
        ndcg5=1/math.log2(1+r) if 0<r<=5 else 0)

def fuse(a,b):
    scores={}
    for channel in (a,b):
        for i,uid in enumerate(channel[:20],1):
            scores[uid]=scores.get(uid,0)+1/(60+i)
    return sorted(scores,key=scores.get,reverse=True)[:10],scores

def high_margin(a,b,hits):
    return bool(a and len(b)>1 and a[0]==b[0] and hits[0]["score"]-hits[1]["score"]>=0.075)

class Arena:
    def __init__(self,embed,pi):
        self.embed=embed
        self.pi=pi
        self.index=BM25Index()
        self.vector=MemoryVectorStore()
    async def build(self):
        docs,_=dataset()
        self.docs={d["_id"]:d for d in docs}
        self.index.index(docs)
        vec=await self.embed.embed([d["content"] for d in docs])
        for d,v in zip(docs,vec): await self.vector.add(d["_id"],v,{})
    async def run(self,q,compare=False):
        t=time.perf_counter()
        a=[d["id"] for d in self.index.search(q,20)]
        ta=time.perf_counter()
        v=await self.embed.embed_query(q)
        hits=await self.vector.search(v,20)
        b=[h["id"] for h in hits]
        tb=time.perf_counter()
        rrf,scores=fuse(a,b)
        confident=high_margin(a,b,hits)
        pool=[{**self.docs[uid],"_rrf":scores[uid]} for uid in rrf]
        tc=time.perf_counter()
        if not confident or compare:
            token=audit.set({})
            try:
                rerank=[x["doc_id"] for x in await rank(self.pi,q,pool,10)]
                engine=audit.get()["retrieve"]["engine"]
            finally:
                audit.reset(token)
        else:
            engine="skip"
            rerank=rrf
        td=time.perf_counter()
        def ms(d):return round(1000*d,3)
        orders={"bm25":a[:10],"bge":b[:10],"rrf":rrf,"full":rerank,"selective":rrf if confident else rerank}
        if not compare: orders.pop("full")
        return dict(orders=orders,engine=engine,skip=confident,margin=hits[0]["score"]-hits[1]["score"],
            ms=dict(bm25=ms(ta-t),bge=ms(tb-ta),rrf=ms(tc-t),full=ms(td-t),selective=ms((tc if confident else td)-t)))
