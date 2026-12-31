"""K8s 服务域 Agent 客户端：Service Discovery、并发调用和部分成功。"""
from __future__ import annotations

import asyncio
from typing import Any

import httpx

from app.config import Settings
from app.utils.logging import get_logger

logger = get_logger(__name__)


class ServiceAgentClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return self.settings.service_agents_enabled and not self.settings.service_domain_id

    @staticmethod
    def slug(service_domain_id: str) -> str:
        return service_domain_id.removeprefix("service_").replace("_", "-")

    def url(self, service_domain_id: str) -> str:
        return self.settings.service_agent_url_template.format(
            service_domain_id=service_domain_id, slug=self.slug(service_domain_id)
        ).rstrip("/")

    async def answer_many(
        self, query: str, service_domain_ids: list[str], session_id: str, user_id: str, memory_context: str = ""
    ) -> tuple[list[dict[str, Any]], list[str]]:
        raw = await asyncio.gather(
            *(self._answer_one(query, service, session_id, user_id, memory_context) for service in service_domain_ids),
            return_exceptions=True,
        )
        results: list[dict[str, Any]] = []
        failed: list[str] = []
        for service, item in zip(service_domain_ids, raw):
            if isinstance(item, BaseException) or item is None:
                failed.append(service)
                if isinstance(item, BaseException):
                    logger.warning("服务域 Agent %s 调用失败: %s", service, item)
            else:
                results.append(item)
        return results, failed

    async def _answer_one(
        self, query: str, service_domain_id: str, session_id: str, user_id: str, memory_context: str = ""
    ) -> dict[str, Any] | None:
        timeout = httpx.Timeout(
            self.settings.service_agent_timeout, connect=self.settings.service_agent_partial_timeout
        )
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{self.url(service_domain_id)}/api/v1/internal/service/answer",
                headers={"X-Internal-Token": self.settings.internal_api_token},
                json={
                    "query": query, "service_domain_id": service_domain_id, "user_id": user_id,
                    "session_id": f"{session_id}:{service_domain_id}",
                    "memory_context": memory_context,
                },
            )
            response.raise_for_status()
            body = response.json()
            return body.get("data") if body.get("code") == 0 else None
