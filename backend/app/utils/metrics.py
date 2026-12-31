"""Prometheus 指标：问答时延、检索命中率、采纳率、成本等。"""
from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

QUERY_TOTAL = Counter("opspilot_query_total", "总问答次数", ["service", "intent"])
QUERY_LATENCY = Histogram("opspilot_query_latency_seconds", "端到端问答时延", ["service"])
LLM_LATENCY = Histogram("opspilot_llm_latency_seconds", "LLM 调用时延", ["model"])
RETRIEVAL_HIT = Counter("opspilot_retrieval_hit_total", "检索命中次数", ["service"])
RETRIEVAL_MISS = Counter("opspilot_retrieval_miss_total", "检索未命中次数", ["service"])
ADOPTION = Counter("opspilot_answer_adoption_total", "回答采纳/点踩次数", ["kind"])  # kind: up/down
LLM_COST = Gauge("opspilot_llm_cost_yuan", "累计 LLM 成本（元）")
FEEDBACK_TOTAL = Counter("opspilot_feedback_total", "反馈总数", ["kind"])
SKILL_TRIGGER = Counter("opspilot_skill_trigger_total", "Skill 触发次数", ["skill"])
SERVICE_AGENT_REQUEST = Counter("opspilot_service_agent_requests_total", "服务域 Agent 请求数", ["service", "status"])
SERVICE_AGENT_INFLIGHT = Gauge("opspilot_service_agent_inflight", "服务域 Agent 当前在途请求", ["service"])
PI_AGENT_EXECUTION = Counter("opspilot_pi_agent_execution_total", "pi Agent 执行次数", ["agent", "status"])


def record_retrieval_hit(service: str, hit: bool) -> None:
    (RETRIEVAL_HIT if hit else RETRIEVAL_MISS).labels(service=service).inc()


def record_adoption(kind: str) -> None:
    ADOPTION.labels(kind=kind).inc()
