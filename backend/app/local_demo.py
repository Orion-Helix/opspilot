"""Single-process, loopback-only demo. Keep retrieval and audit in the ordinary Harness."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
import re

import httpx
from fastapi import APIRouter, Request, Depends
from fastapi.responses import StreamingResponse
from app.api.deps import require_user
from app.api.schemas import ChatRequest

from app.harness.agents.answer_agent import AnswerAgent
from app.harness.agents.intent_agent import IntentAgent
from app.harness.agents.query_rewriter import QueryRewriter
from app.harness.agents.service_router import ServiceRouter, SERVICE_KEYWORDS
from app.harness.agents.verifier_agent import VerifierAgent
from app.harness.base import Answer, Citation, VerificationResult
from app.harness import telemetry
from app.utils.logging import get_logger

logger = get_logger(__name__)
OLLAMA = "http://127.0.0.1:11434"
MORE = {
    "service_k8s": ["oom", "内存溢出", "137", "crashloop", "反复重启"],
    "service_db": ["max_connections", "pool exhaustion", "连接耗尽"],
    "service_app": ["p95", "p99", "延迟", "latency"],
    "service_release": ["发生产", "变更窗口", "节假日", "紧急变更"],
    "service_security": ["凭证", "轮转"],
}
TERMS = {
    "oom": "OOMKilled memory working set events requests limits burst leak restart mitigation",
    "crashloop": "CrashLoopBackOff exit code previous log ConfigMap revision",
    "502": "Bad Gateway upstream application latency DNS",
    "mysql": "database connection pool Threads_connected max_connections",
    "pvc": "capacity inode volume expansion storage class",
    "发布": "production change window rollback approval",
    "凭证": "credential rotation secret validation",
}
FOLLOWUP = re.compile(r"^(那|如果|它|这个|还要|然后|之后|接下来|能否|可以|需要|哪些|为什么|如何验证|多久|怎么验证|再说|是否|给我|这时|直接)")


async def bootstrap(c):
    from scripts.seed_data import SERVICE_DOMAINS, GLOSSARY, MAINTENANCE_CALENDAR
    from scripts.ingest_runbook_files import resolve_service

    if not c.settings.full_stack and (c.settings.storage_mode != "memory" or c.settings.vector_backend != "memory"):
        raise RuntimeError("演示模式只允许使用独立内存存储")
    now = datetime.now(timezone.utc).isoformat()
    for d in SERVICE_DOMAINS:
        if await c.store.get("service_domains", d["_id"]):
            continue
        await c.store.upsert_service_domain({
            **d, "agent_config": {"model": c.settings.ollama_model, "temperature": 0},
            "created_at": now, "updated_at": now,
        })
    for i, entry in enumerate(GLOSSARY):
        await c.store.upsert_glossary({"_id": f"seed_{i}", **entry, "service_domain_id": ""})
    if not await c.global_memory.get_maintenance_calendar():
        await c.global_memory.set_maintenance_calendar(MAINTENANCE_CALENDAR)
    root = Path(__file__).resolve().parents[2] / "runbook_files"
    files = sorted(root.rglob("*.md"))
    if c.settings.full_stack:
        files.extend(sorted((root.parent / "postmortems").rglob("*.md")))
    if not files:
        raise RuntimeError("缺少 runbook_files 下的 Markdown 手册")
    for f in files:
        domain = resolve_service(f.relative_to(root.parent))
        if any(d.get("source",{}).get("file_name")==f.name for d in await c.store.list_documents(domain)):
            continue
        doc = await c.indexer.ingest(f, service_domain_id=domain, uploaded_by="demo")
        raw = f.read_text(encoding="utf-8")
        version = re.search(r"\*\*Version:\*\*\s*([\d.]+)", raw)
        await c.store.update_document(doc["_id"], {
            "version": version[1] if version else doc["version"],
            "title": raw.splitlines()[0].lstrip("# "),
            "doc_type": "Postmortem" if "Postmortem" in raw.splitlines()[0] else "SOP" if "SOP" in raw.splitlines()[0] else "Runbook",
        })


class LocalRouter(ServiceRouter):
    async def route(self, query):
        domains = await self.store.list_service_domains()
        names = {d["_id"]: d["name"] for d in domains}
        q = query.lower()
        found, reasons = [], []
        for domain, keys in SERVICE_KEYWORDS.items():
            hits = [k for k in keys + MORE.get(domain, []) if k in q and
                    not (k == "api" and re.search(r"[-_]api", q))]
            if domain=="service_app" and hits==["应用"] and "502" in q:
                continue
            if hits and domain in names:
                found.append(domain)
                reasons.append(f"{names[domain]} · {hits[0]}")
        return self._result(found, "keyword" if found else "none",
                            0.8 if found else 0, reasons, names)


class LocalIntent(IntentAgent):
    async def infer(self, query, user_id="", memory_context=""):
        return self._keyword_fallback(query)


class LocalRewrite(QueryRewriter):
    async def rewrite(self, query, intent=None, memory_context=""):
        terms = [v for k, v in TERMS.items() if k in query.lower()]
        for row in await self.store.list_glossary():
            if any(k.lower() in query.lower() for k in [row["canonical"], *row["synonyms"]]):
                terms.append(row["canonical"])
        return self._dedupe([query, " ".join(terms).strip()])


async def expand_documents(store, hits, query):
    """Collapse hits to their parent runbook and bring back adjacent diagnosis/mitigation sections."""
    selected = {}
    q = query.lower()
    for hit in hits:
        key = hit["doc_id"]
        if key in selected:
            continue
        doc = await store.get_document(key)
        if not doc or doc["status"] != "active":
            continue
        title = doc["title"].lower()
        if "502" in q and ("502" in title or "gateway" in title):
            history = any(t in q for t in ("复盘", "pm-502-01", "postmortem"))
            if history != (doc.get("doc_type") == "Postmortem"):
                continue
        # Do not confuse two Kubernetes failure modes just because both mention pods.
        if "crashloop" in title and any(x in q for x in ("oom", "137", "内存溢出")) and "crashloop" not in q:
            continue
        if "oomkilled" in title and ("crashloop" in q or "反复重启" in q) and "oom" not in q:
            continue
        parts = sorted(await store.list_chunks_by_doc(key), key=lambda p: p["chunk_index"])
        text = "\n".join((p["section_title"] + "\n" + p["content"]).strip() for p in parts)
        selected[key] = {**hit, "content": text[:1800], "doc_title": doc["title"],
                         "version": doc["version"], "chunk_index": 0, "section_path": [doc["version"]],
                         "source_ids": [p["_id"] for p in parts]}
    return list(selected.values())[:3]


def cited_numbers(text):
    return sorted({int(i) for i in re.findall(r"\[来源(\d{1,4})\]", text)})


class LocalAnswer(AnswerAgent):
    def __init__(self, llm, store, settings):
        super().__init__(llm, store)
        self.settings = settings
        self.gate = asyncio.Lock()

    async def _generate(self, prompt):
        if self.settings.full_stack:
            result = await self.pi_runtime.run_text("answer",
                "你是 OpsPilot。只根据所给手册简洁回答中文运维问题。首句直接作答，最多四句，每个结论末尾用[来源1]这样的编号。"
                "不得自行执行操作、假称有实时监控或输出命令。仅当明确提到变更时才谈审批。手册未说明则只回复证据不足。",
                prompt, timeout_seconds=self.settings.ollama_timeout)
            if not result:
                raise ValueError("pi-agent 调用失败")
            return result.strip()
        opts = {"num_ctx": 4096, "num_predict": 340, "temperature": 0, "seed": 17}
        if self.settings.ollama_cpu:
            opts.update(num_gpu=0, num_thread=8)
        payload = {
            "model": self.settings.ollama_model, "stream": False, "keep_alive": "10m",
            "messages": [
                {"role": "system", "content": (
                    "你是 OpsPilot，只依据提供的手册用中文回答当前运维问题，直接给结论、核查步骤和必要的审批条件。"
                    "不执行任何操作，不编造、不声称已观察到实时数据，不输出命令。每段末尾写[来源1]这样的编号。"
                    "若资料没有答案，只输出「证据不足」。只写与问题直接相关的内容，最多3句，限120字。"
                    "不得补充手册没有的回滚、执行命令或操作时机。"
                )},
                {"role": "user", "content": prompt},
            ], "options": opts,
        }
        if "qwen" in self.settings.ollama_model:
            payload["think"] = False
        async with asyncio.timeout(self.settings.ollama_timeout):
            async with self.gate, httpx.AsyncClient(trust_env=False, timeout=self.settings.ollama_timeout) as client:
                response = await client.post(OLLAMA + "/api/chat", json=payload)
                response.raise_for_status()
                body = response.json()
                if body.get("done_reason") == "length":
                    raise ValueError("truncated")
                return body["message"]["content"].strip()

    async def generate(self, query, chunks, rules=None, intent=None, user_prefs=None,
                       extra_instructions="", memory_context=""):
        if telemetry.needs_live_data(query):
            return telemetry.refusal()
        abstain = Answer(content="当前生效的手册中没有足够证据。请补充服务名称、错误码或告警现象，我不会据此执行操作。",
                         generation="abstain", confidence=0)
        if not chunks:
            return abstain
        citations = [Citation(doc_id=h["doc_id"], doc_title=h.get("doc_title", h["doc_id"]),
                              service_domain_id=h["service_domain_id"], chunk_index=h["chunk_index"],
                              section_path=h.get("section_path", []), snippet=h["content"]) for h in chunks]
        source = "\n\n".join(f"[来源{i}] {c.doc_title}\n{c.snippet}" for i, c in enumerate(citations, 1))
        if self.settings.local_extract_only:
            return Answer(content="以下为检索到的手册原文，请人工核对。\n\n" + source,
                          citations=citations, generation="extract",
                          service_domain_ids=sorted({c.service_domain_id for c in citations}))
        constraints = "\n".join(r["content"] for r in (rules or []))
        extra_instructions = "；".join(part for part in extra_instructions.split("；")
                                      if not part.startswith("使用输出模板"))
        if telemetry.unsupported_observation(memory_context):
            # Do not feed spurious observations from pre-fix conversation summaries back to the model.
            memory_context = ""
        prompt = (f"规则：{constraints}\n{extra_instructions}\n"
                  f"记忆只用于理解追问和格式偏好，不是证据：{memory_context[:800]}\n"
                  f"生效手册：\n{source}\n\n当前问题：{query}")
        reason = ""
        try:
            text = await self._generate(prompt)
            if telemetry.unsupported_observation(text):
                return telemetry.refusal()
            if text.strip("。 「」") == "证据不足":
                return abstain
            text = re.sub(r"[【\[]\s*(?:来源|资料|参考|Source)?\s*[:：]?\s*(\d+)\s*[】\]]", r"[来源\1]", text)
            text = text.replace("**", "")
            if telemetry.unsupported_tool(text, source):
                reason = "手册未提供模型提及的查询工具或命令"
            if not text or not cited_numbers(text) or any(i < 1 or i > len(chunks) for i in cited_numbers(text)):
                reason = "模型未给出有效的引用编号"
            if re.search(r"(立即|直接|自动)(执行|进行)?(回滚|重启|删除|扩容|修改生产)", text) and not re.search(r"(不要|不能|不可|不应|不得|禁止|不建议|不可以|避免)(直接|立即|自动)", text):
                reason = "检测到需要人工审批的操作建议"
        except (TimeoutError, httpx.TimeoutException):
            reason = "本地模型响应超时"
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning("local generation unavailable: %s", type(exc).__name__)
            reason = "本地模型未就绪或输出不完整"
        if reason:
            text = "以下为检索到的手册原文，请人工核对。\n\n" + source
        return Answer(content=text, citations=citations, service_domain_ids=sorted({c.service_domain_id for c in citations}),
                      generation="extract" if reason else self.settings.ollama_model, fallback_reason=reason)


class LocalVerifier(VerifierAgent):
    def __init__(self, llm, store):
        super().__init__(llm)
        self.store = store

    async def verify(self, query, answer, chunks):
        if (answer.evidence_gap == telemetry.GAP or telemetry.needs_live_data(query)
                or telemetry.unsupported_observation(answer.content)):
            return telemetry.unavailable()
        if answer.generation == "abstain":
            return VerificationResult(False, 0, ["证据不足，未生成诊断"])
        if answer.generation != "extract" and telemetry.unsupported_tool(answer.content, "\n".join(c["content"] for c in chunks)):
            return VerificationResult(False, 0, ["手册未支持该工具或命令"])
        ids = cited_numbers(answer.content)
        if not ids or any(i < 1 or i > len(chunks) for i in ids):
            return VerificationResult(False, 0, ["缺少有效引用"])
        for i in ids:
            cite = answer.citations[i-1]
            hit = chunks[i-1]
            doc = await self.store.get_document(cite.doc_id)
            if not doc or doc["status"] != "active" or doc["version"] != hit.get("version", doc["version"]) or hit["doc_id"] != cite.doc_id or doc["service_domain_id"]!=cite.service_domain_id:
                return VerificationResult(False, 0, ["来源失效或版本发生变化"])
        return VerificationResult(True, 1, [])


async def worker(c):
    from scripts.async_worker import process
    while True:
        for job in await c.job_queue.next_jobs():
            try:
                result = await process(c, job)
                await c.job_queue.finish(job, "completed", result)
            except Exception as exc:
                logger.exception("demo job failed")
                await c.job_queue.finish(job, "failed", {"error": str(exc)})
        await asyncio.sleep(0.3)


demo_router = APIRouter(prefix="/demo")


@demo_router.post("/diagnose")
async def diagnose(body: ChatRequest, request: Request, user: dict = Depends(require_user)):
    from app.api.routes.chat import _assert_session_owner
    c = request.app.state.container
    await _assert_session_owner(c, body.session_id or "", user["id"])

    async def stream():
        queue = asyncio.Queue()

        async def run():
            try:
                result = await c.orchestrator.answer(body.query, session_id=body.session_id or "",
                    user_id=user["id"], service_domain_ids=body.service_domain_ids,
                    on_retrieved=lambda info: queue.put_nowait({"retrieval": info}))
                queue.put_nowait({"result": result})
            except Exception:
                logger.exception("diagnose failed")
                queue.put_nowait({"error": "诊断失败，请重试或查看控制台。"})

        task = asyncio.create_task(run())
        try:
            while True:
                event = await queue.get()
                yield json.dumps(event, ensure_ascii=False) + "\n"
                if "retrieval" not in event:
                    break
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    return StreamingResponse(stream(), media_type="application/x-ndjson")


@demo_router.get("/status")
async def status(request: Request):
    c = request.app.state.container
    if c.settings.local_extract_only:
        return {"app": "opspilot", "version": getattr(request.app.state,"desk_version","12.0"), "mode": "cpu-extract",
                "trial_readonly": getattr(request.app.state,"trial_readonly",False),
                "full": False, "available": False, "cpu": True, "model": None,
                "domains": len(await c.store.list_service_domains()),
                "documents": len(await c.store.list_documents(status="active"))}
    available = False
    try:
        async with httpx.AsyncClient(timeout=1, trust_env=False) as client:
            models = (await client.get(OLLAMA + "/api/tags")).json()["models"]
            available = any(m["name"] == c.settings.ollama_model for m in models)
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        pass
    infra = {}
    if c.settings.full_stack:
        from app.full_stack import check_services
        infra = await check_services(c)
        available = all(infra.get(k) for k in ("gpu","pi","mongo","redis"))
    return {"app": "opspilot", "version":"4.0" if c.settings.full_stack else "lite", "model": c.settings.ollama_model, "available": available,
            "full":c.settings.full_stack, "services":infra,
            "cpu": c.settings.ollama_cpu, "domains": len(await c.store.list_service_domains()),
            "documents": len(await c.store.list_documents(status="active"))}


@demo_router.get("/library")
async def library(request: Request, user: dict = Depends(require_user)):
    store = request.app.state.container.store
    docs = await store.list_documents(service_domain_id=user.get("service_domain_id") or None, status="active")
    result = []
    for doc in docs:
        parts = sorted(await store.list_chunks_by_doc(doc["_id"]), key=lambda x: x["chunk_index"])
        result.append({"title": doc["title"], "domain": doc["service_domain_id"], "version": doc["version"],
                       "text": "\n\n".join((p["section_title"] + "\n" + p["content"]).strip() for p in parts)})
    return result


@demo_router.get("/samples")
async def samples(request: Request, user: dict = Depends(require_user)):
    name = "gpu-interview.json" if request.app.state.container.settings.full_stack else "local-interview.json"
    path = Path(__file__).resolve().parents[1] / "evaluation" / name
    if user.get("service_domain_id") or not path.is_file():
        return {"samples": []}
    return json.loads(path.read_text(encoding="utf-8"))
