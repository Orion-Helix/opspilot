"""Retrieval Agent：执行混合检索（BM25 + 向量 + Rerank），返回 top-k chunks。"""
from __future__ import annotations

from typing import Any, Optional

from app.llm.embeddings import EmbeddingClient
from app.retrieval.hybrid import HybridRetriever
from app.utils.logging import get_logger

logger = get_logger(__name__)


class RetrievalAgent:
    def __init__(self, hybrid: HybridRetriever, embeddings: EmbeddingClient, store) -> None:
        self.hybrid = hybrid
        self.embeddings = embeddings
        self.store = store

    async def retrieve(self, queries: list[str], service_domain_ids: Optional[list[str]] = None, top_k: int = 5) -> list[dict[str, Any]]:
        """多 query × 多服务域并行检索，合并去重。"""
        if not queries:
            return []
        service_domain_ids = service_domain_ids or [None]
        seen: dict[str, dict[str, Any]] = {}

        for query in queries:
            vec = await self.embeddings.embed_query(query)
            for service_domain_id in service_domain_ids:
                if service_domain_id == "service_all":
                    service_domain_id = None
                hits = await self.hybrid.retrieve(query, vec, service_domain_id=service_domain_id)
                for h in hits:
                    id_ = h.get("id", "")
                    if id_ and (id_ not in seen or h.get("_rrf",0) > seen[id_].get("_rrf",0)):
                        seen[id_] = h

        # 检索后统一从持久化存储回填完整 chunk，避免向量库只返回 metadata
        # 导致正文、关键词和章节信息缺失；同时在返回前强制校验文档仍为 active。
        chunks: list[dict[str, Any]] = []
        for chunk_id, hit in seen.items():
            stored = await self.store.get("chunks", chunk_id)
            if not stored:
                continue
            doc = await self.store.get_document(stored.get("doc_id", ""))
            if not doc or doc.get("status") != "active":
                continue
            if stored.get("service_domain_id")!=doc.get("service_domain_id"):
                continue
            if None not in service_domain_ids and "service_all" not in service_domain_ids and doc["service_domain_id"] not in service_domain_ids:
                continue
            full = dict(hit)
            full.update(stored)
            full["id"] = chunk_id
            full["doc_title"] = doc.get("title", "")
            full["version"] = doc.get("version", "")
            chunks.append(full)
        chunks.sort(key=lambda x: x.get("rerank_score", x.get("_rrf", x.get("score", 0.0))), reverse=True)
        if getattr(self,"pi",None) and chunks:
            from app.full_stack import rank
            return await rank(self.pi,queries[0],chunks,top_k)
        return chunks[:top_k]
