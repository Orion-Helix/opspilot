"""Runbook/SOP metadata extraction and local keyword extraction."""
from __future__ import annotations

from typing import Any

from app.llm.client import ChatMessage, LLMClient
from app.utils.logging import get_logger

logger = get_logger(__name__)

EXTRACT_PROMPT = """你是工程运维 Runbook / SOP 元数据抽取助手。仅输出 JSON。

字段：
- effective_date: 生效日期 YYYY-MM-DD，无则 null
- doc_type: runbook|sop|postmortem|guide|policy|other
- keywords: 3-8 个技术关键词
- applicable_scope: prod|staging|dev|all 的子集
- cross_refs: 文中引用的其他 Runbook/SOP/Postmortem 文件名，无则 []

JSON：
{{"effective_date": null, "doc_type": "runbook", "keywords": [], "applicable_scope": ["all"], "cross_refs": []}}

文档标题：{title}
文档文本：
{text}
"""


class MetadataExtractor:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    async def extract(self, title: str, text: str) -> dict[str, Any]:
        text = text[:6000]
        try:
            data = await self.llm.complete_json(
                [
                    ChatMessage.system("你是严谨的工程运维 Runbook / SOP 元数据抽取助手。"),
                    ChatMessage.user(EXTRACT_PROMPT.format(title=title, text=text)),
                ],
                temperature=0.0,
            )
            return self._normalize(data)
        except Exception as exc:  # noqa: BLE001
            logger.warning("元数据抽取失败(%s)，使用默认值", exc)
            return {"effective_date": None, "doc_type": "other", "keywords": [], "applicable_scope": ["all"], "cross_refs": []}

    @staticmethod
    def _normalize(data: Any) -> dict[str, Any]:
        if not isinstance(data, dict):
            data = {}
        allowed_types = {"runbook", "sop", "postmortem", "guide", "policy", "other"}
        allowed_scope = {"prod", "staging", "dev", "all"}
        return {
            "effective_date": data.get("effective_date") or None,
            "doc_type": data.get("doc_type") if data.get("doc_type") in allowed_types else "other",
            "keywords": [str(k) for k in (data.get("keywords") or [])][:8],
            "applicable_scope": [s for s in (data.get("applicable_scope") or []) if s in allowed_scope] or ["all"],
            "cross_refs": [str(r) for r in (data.get("cross_refs") or [])],
        }


def extract_keywords(text: str, top_k: int = 6) -> list[str]:
    """jieba TF-IDF keyword extraction used by chunk/BM25 enrichment."""
    try:
        import jieba.analyse
        return jieba.analyse.extract_tags(text, topK=top_k, withWeight=False)
    except Exception:  # noqa: BLE001
        return []
