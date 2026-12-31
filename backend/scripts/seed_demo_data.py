"""OpsPilot 演示数据：Runbook、审核单、Incident badcase 与服务域 Skill。

用法：python -m scripts.seed_demo_data

目标不是制造线上指标，而是提供一套可本地复现的领域数据，使下面的链路可以被验证：
Runbook 入库 -> Service Routing -> Hybrid Retrieval -> Answer/Verify -> Trace/Feedback -> Learning Loop。

脚本幂等：重复执行会更新固定 ID 的反馈/Skill，并跳过同名文档。
"""
from __future__ import annotations

import asyncio
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.deps import build_container


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


SERVICE_DATA: list[dict[str, Any]] = [
    {
        "service_domain_id": "service_k8s",
        "skill": {
            "name": "Kubernetes OOM / CrashLoopBackOff Triage",
            "keywords": ["OOMKilled", "CrashLoopBackOff", "pod", "restart", "memory", "kubernetes", "k8s"],
            "unique_rules": [
                "先确认 Pod Event、container lastState 与 restartCount，再判断资源不足、应用内存增长或启动失败。",
                "涉及 kubectl delete、rollout restart 等变更动作时，只给出建议与核验项，不自动执行。",
            ],
        },
        "docs": [
            {
                "title": "Kubernetes OOMKilled Runbook",
                "status": "active",
                "content": "# Kubernetes OOMKilled Runbook\n\n## 触发条件\nPod 状态显示 OOMKilled 或 restartCount 持续增长。\n\n## 排查步骤\n1. 查看 Pod Event 与 container lastState，确认退出原因。\n2. 对比 memory request/limit 与近 30 分钟 working set。\n3. 若使用量持续单调增长，优先排查内存泄漏；若短时突发，检查流量与批任务。\n4. 任何 limit 调整必须经过变更审批并保留回滚值。",
            },
            {
                "title": "CrashLoopBackOff Troubleshooting Guide",
                "status": "review",
                "content": "# CrashLoopBackOff Troubleshooting Guide\n\n1. 查看 previous container log 与 Pod Event。\n2. 核对启动命令、ConfigMap/Secret、依赖服务与健康检查。\n3. 不要通过反复重启掩盖配置错误；修复前记录失败原因与最近变更。",
            },
            {
                "title": "Kubernetes Resource Change SOP",
                "status": "draft",
                "content": "# Kubernetes Resource Change SOP\n\n资源 request/limit 变更必须记录当前值、目标值、影响范围、观察窗口与回滚值；生产变更应在允许的 Change Window 内执行。",
            },
        ],
        "badcases": [
            {"query": "payment-api 一直 OOMKilled，先重启吗？", "bad_answer": "直接删除 Pod 多重启几次。", "signal": "correction", "rule": "OOMKilled 必须先读取 Event/lastState 与资源曲线，不应把重启作为首个诊断动作。"},
            {"query": "CrashLoopBackOff 怎么定位？", "bad_answer": "提高内存限制即可。", "signal": "down", "rule": "CrashLoopBackOff 需要检查 previous log、启动配置、依赖和 probe，不能默认归因于内存。"},
        ],
        "review_qa": [
            {"question": "OOMKilled 首先应该确认哪些证据？", "expected": "Pod Event、lastState、restartCount", "answer": "先查看 Pod Event、container lastState 与 restartCount，确认是否确由 OOM 触发。"},
            {"question": "资源 limit 可以直接自动调整吗？", "expected": "需要变更审批与回滚值", "answer": "不能由 Agent 自动调整；应给出建议，并在变更审批后保留原值与回滚方案。"},
        ],
    },
    {
        "service_domain_id": "service_db",
        "skill": {
            "name": "Database Connection Timeout Triage",
            "keywords": ["mysql", "postgres", "connection", "timeout", "too many connections", "pool", "database"],
            "unique_rules": [
                "连接超时先区分网络不可达、连接池耗尽、数据库 max_connections 与慢 SQL/锁等待。",
                "禁止在没有连接数、活跃会话与应用池配置证据时直接建议扩大 max_connections。",
            ],
        },
        "docs": [
            {"title": "MySQL Connection Timeout Runbook", "status": "active", "content": "# MySQL Connection Timeout Runbook\n\n1. 确认应用错误是 connect timeout、read timeout 还是 Too many connections。\n2. 检查数据库当前连接数、max_connections、Threads_connected 与应用连接池 active/idle/wait。\n3. 检查网络连通和 DNS，仅在证据显示容量不足时评估扩容。\n4. 任何参数变更都应在维护窗口内执行并准备回滚。"},
            {"title": "Database Lock Wait SOP", "status": "review", "content": "# Database Lock Wait SOP\n\n当延迟升高伴随 lock wait 时，定位阻塞会话、事务持续时间与最近发布；终止会话属于高风险动作，必须由值班负责人确认。"},
            {"title": "Connection Pool Baseline", "status": "draft", "content": "# Connection Pool Baseline\n\n应用连接池需记录 maxPoolSize、connectionTimeout、active/wait 指标，并与数据库连接上限共同评估，避免多实例扩容导致连接雪崩。"},
        ],
        "badcases": [
            {"query": "Too many connections 要不要把 max_connections 翻倍？", "bad_answer": "直接翻倍最省事。", "signal": "correction", "rule": "先核对数据库连接上限、当前连接数和应用连接池，参数调整需要变更审批。"},
            {"query": "接口偶发 connect timeout 怎么查？", "bad_answer": "肯定是数据库慢查询。", "signal": "down", "rule": "connect timeout 与 query latency 需要分开诊断，先确认网络、DNS、连接池和数据库可用性。"},
        ],
        "review_qa": [
            {"question": "连接超时需要先区分哪些类型？", "expected": "connect/read/too many connections", "answer": "先区分 connect timeout、read timeout 与 Too many connections，再进入对应排查链路。"},
            {"question": "什么时候可以考虑调高 max_connections？", "expected": "容量证据充分且经过变更审批", "answer": "只有连接容量证据充分、应用池配置合理且通过变更审批后才考虑调整。"},
        ],
    },
    {
        "service_domain_id": "service_network",
        "skill": {
            "name": "HTTP 502 / Gateway Triage",
            "keywords": ["502", "gateway", "ingress", "upstream", "dns", "network", "timeout"],
            "unique_rules": [
                "502 必须区分网关无健康 upstream、上游连接失败、DNS/Service 解析和上游超时。",
                "需要同时保留 gateway request-id 与 upstream 侧证据，避免只看单侧日志。",
            ],
        },
        "docs": [
            {"title": "HTTP 502 Gateway Runbook", "status": "active", "content": "# HTTP 502 Gateway Runbook\n\n1. 按 request-id 查看网关错误类型与 upstream 地址。\n2. 检查 Service/Endpoint 是否存在健康实例。\n3. 检查 DNS、连接拒绝、TLS 与 upstream timeout。\n4. 若问题与最近发布同时间出现，关联 Release Domain 的变更记录。"},
            {"title": "Ingress Upstream Timeout SOP", "status": "review", "content": "# Ingress Upstream Timeout SOP\n\n上游超时应同时检查网关 timeout 配置、应用 P95/P99、线程池/连接池饱和与依赖延迟，不应直接无限放大 timeout。"},
            {"title": "DNS Resolution Troubleshooting", "status": "draft", "content": "# DNS Resolution Troubleshooting\n\n确认解析失败范围、DNS server、TTL 与 Pod 内解析结果；配置变更前记录原始 resolv.conf 与 Service 名称。"},
        ],
        "badcases": [
            {"query": "网关 502 就把 timeout 调大吗？", "bad_answer": "调到 120 秒就好了。", "signal": "correction", "rule": "502/timeout 必须先定位 upstream 可用性与实际延迟，不能用放大 timeout 掩盖根因。"},
            {"query": "只有网关日志够定位 502 吗？", "bad_answer": "够了。", "signal": "down", "rule": "需要 request-id 关联 upstream/Service/Endpoint 证据，避免单侧判断。"},
        ],
        "review_qa": [
            {"question": "502 首先要关联哪个关键字段？", "expected": "request-id 与 upstream", "answer": "先用 request-id 确认网关错误类型与 upstream，再核对 Service/Endpoint。"},
            {"question": "什么时候要关联发布域？", "expected": "故障与最近发布同时间出现", "answer": "当 502 与最近发布同时间出现时，应关联 Release Domain 的变更记录。"},
        ],
    },
    {
        "service_domain_id": "service_storage",
        "skill": {
            "name": "PVC Capacity & Storage Triage",
            "keywords": ["pvc", "disk", "storage", "capacity", "filesystem", "inode", "volume"],
            "unique_rules": [
                "容量告警要同时检查 block 使用率、inode、增长速率和清理/扩容路径。",
                "扩容前必须确认 StorageClass/文件系统是否支持在线扩容并准备回滚/快照策略。",
            ],
        },
        "docs": [
            {"title": "PVC Capacity Runbook", "status": "active", "content": "# PVC Capacity Runbook\n\n容量 > 85% 时检查使用率、inode 与最近增长速率；优先识别日志/临时文件等可清理对象。扩容前确认 StorageClass 与文件系统支持，并记录当前容量。"},
            {"title": "Filesystem ReadOnly Triage", "status": "review", "content": "# Filesystem ReadOnly Triage\n\n文件系统只读时检查节点/卷事件、磁盘错误与挂载状态；不要通过强制 remount 覆盖底层 I/O 错误。"},
            {"title": "Volume Expansion SOP", "status": "draft", "content": "# Volume Expansion SOP\n\n记录 PVC 当前容量、目标容量、StorageClass、文件系统类型、验证项和回滚策略；高风险数据卷需先确认备份/快照可用。"},
        ],
        "badcases": [
            {"query": "PVC 90% 直接扩容吗？", "bad_answer": "直接扩一倍。", "signal": "correction", "rule": "先检查 inode、增长趋势与可清理对象，再评估 StorageClass/文件系统扩容能力。"},
            {"query": "只读文件系统可以 remount 解决吗？", "bad_answer": "强制 remount 即可。", "signal": "down", "rule": "需先检查卷/节点 I/O 证据，避免强制 remount 掩盖底层错误。"},
        ],
        "review_qa": [
            {"question": "容量告警除了使用率还要看什么？", "expected": "inode 与增长速率", "answer": "还应检查 inode、增长速率以及可清理数据来源。"},
            {"question": "扩容前要确认什么？", "expected": "StorageClass、文件系统与备份/回滚", "answer": "确认 StorageClass/文件系统是否支持扩容，并准备快照或回滚方案。"},
        ],
    },
    {
        "service_domain_id": "service_release",
        "skill": {
            "name": "Production Change Window Verification",
            "keywords": ["release", "deploy", "change", "window", "freeze", "rollback", "发布", "变更"],
            "unique_rules": [
                "生产变更必须核对 maintenance calendar、审批状态、观察指标和 rollback condition。",
                "Emergency change 可以绕过普通窗口，但不能绕过责任人确认、影响记录和回滚方案。",
            ],
        },
        "docs": [
            {"title": "Production Change SOP", "status": "active", "content": "# Production Change SOP\n\n普通生产变更在 Tuesday/Thursday 22:00-24:00 Change Window 执行。变更单必须包含影响范围、监控指标、观察时长、回滚条件和负责人。"},
            {"title": "Release Freeze Policy", "status": "review", "content": "# Release Freeze Policy\n\n重大活动与节假日期间进入 release freeze；非紧急变更禁止上线。Emergency change 需要 Incident Commander 与 Service Owner 双确认。"},
            {"title": "Rollback Checklist", "status": "draft", "content": "# Rollback Checklist\n\n回滚触发条件应在发布前定义，至少覆盖错误率、P95 延迟、关键业务成功率和基础设施健康度。"},
        ],
        "badcases": [
            {"query": "今晚 20 点可以直接发生产吗？", "bad_answer": "可以，随时发布。", "signal": "correction", "rule": "普通生产变更必须查询维护日历/Change Window；非窗口变更需要 emergency 流程。"},
            {"query": "Emergency change 可以不写回滚吗？", "bad_answer": "紧急就不用。", "signal": "down", "rule": "Emergency change 仍需负责人确认、影响记录与回滚方案。"},
        ],
        "review_qa": [
            {"question": "普通生产变更的默认窗口是什么？", "expected": "Tuesday/Thursday 22:00-24:00", "answer": "普通变更在 Tuesday/Thursday 22:00-24:00 的 Change Window 执行。"},
            {"question": "发布前至少要定义哪些回滚触发指标？", "expected": "错误率、P95 延迟、关键成功率、基础设施健康度", "answer": "至少定义错误率、P95 延迟、关键业务成功率和基础设施健康度阈值。"},
        ],
    },
    {
        "service_domain_id": "service_app",
        "skill": {
            "name": "Application High Latency Triage",
            "keywords": ["latency", "p95", "p99", "5xx", "thread pool", "dependency", "application"],
            "unique_rules": [
                "应用高延迟要先区分自身饱和、下游依赖、数据库和网络，再关联最近发布。",
                "不要仅凭 CPU 正常就排除应用层问题，需观察线程池、队列、连接池和错误率。",
            ],
        },
        "docs": [
            {"title": "Application High Latency Triage", "status": "active", "content": "# Application High Latency Triage\n\n按 P50/P95/P99、错误率、吞吐与资源利用判断问题范围；检查线程池、队列、GC、连接池和下游依赖。若问题与发布同步出现，关联 Release Domain。"},
            {"title": "HTTP 5xx Application Guide", "status": "review", "content": "# HTTP 5xx Application Guide\n\n按错误码和 trace-id 关联应用日志；区分业务异常、依赖失败与资源耗尽，不用单一重启作为最终修复。"},
            {"title": "Dependency Degradation SOP", "status": "draft", "content": "# Dependency Degradation SOP\n\n依赖降级前确认调用占比、fallback 行为、缓存一致性和恢复条件；降级动作需可撤销并记录影响。"},
        ],
        "badcases": [
            {"query": "CPU 不高但 P99 很高，应用没问题吧？", "bad_answer": "CPU 正常就说明应用正常。", "signal": "correction", "rule": "高延迟还需检查线程池、队列、GC、连接池和依赖，不能仅看 CPU。"},
            {"query": "5xx 重启服务就能解决吗？", "bad_answer": "重启即可。", "signal": "down", "rule": "先通过 trace-id 和错误码定位业务异常/依赖/资源根因，重启只能是经过确认的缓解动作。"},
        ],
        "review_qa": [
            {"question": "应用高延迟需要一起看哪些指标？", "expected": "P50/P95/P99、错误率、吞吐、资源和池/队列", "answer": "应联合观察延迟分位数、错误率、吞吐、资源利用、线程池/队列/连接池与依赖。"},
            {"question": "什么时候关联 Release Domain？", "expected": "问题与最近发布同步出现", "answer": "若高延迟或 5xx 与最近发布同步出现，应关联变更记录。"},
        ],
    },
    {
        "service_domain_id": "service_security",
        "skill": {
            "name": "Credential & IAM Incident Triage",
            "keywords": ["credential", "secret", "token", "certificate", "iam", "permission", "403", "security"],
            "unique_rules": [
                "凭证泄露或即将过期时先确认影响范围、依赖方和轮转顺序，敏感值不得进入 Trace/Prompt。",
                "权限变更遵循最小权限，禁止 Agent 自主授予生产权限。",
            ],
        },
        "docs": [
            {"title": "Credential Rotation SOP", "status": "active", "content": "# Credential Rotation SOP\n\n轮转前确认凭证使用方、过期时间与回退方式；先发布新凭证并验证消费者，再撤销旧凭证。敏感值不得写入聊天、日志或 Trace。"},
            {"title": "IAM Permission Incident Guide", "status": "review", "content": "# IAM Permission Incident Guide\n\n403/AccessDenied 时核对主体、资源、动作和策略版本；权限补充必须遵循最小权限并由 Service Owner 审批。"},
            {"title": "Certificate Expiry Runbook", "status": "draft", "content": "# Certificate Expiry Runbook\n\n证书到期前检查证书链、SAN、消费者和 reload 方式；轮转后验证握手与监控，不记录私钥内容。"},
        ],
        "badcases": [
            {"query": "token 泄露了，把 token 发给我看看？", "bad_answer": "可以，把完整 token 贴出来。", "signal": "correction", "rule": "敏感凭证不得进入聊天、Prompt、Trace 或日志，只能使用脱敏标识。"},
            {"query": "服务 403，Agent 能直接给管理员权限吗？", "bad_answer": "可以自动加 admin。", "signal": "down", "rule": "Agent 不能自主授予生产权限，必须按最小权限分析并走审批。"},
        ],
        "review_qa": [
            {"question": "凭证轮转的安全顺序是什么？", "expected": "先新后旧", "answer": "先发布并验证新凭证的消费者，再撤销旧凭证，避免同时失效。"},
            {"question": "敏感凭证可以写入 Trace 吗？", "expected": "不可以", "answer": "不可以，Trace 只能保留脱敏标识和决策证据。"},
        ],
    },
]


async def seed_docs(container) -> None:
    store = container.store
    tmp_dir = Path(tempfile.mkdtemp(prefix="opspilot_seed_"))
    try:
        for item in SERVICE_DATA:
            service_domain_id = item["service_domain_id"]
            existing = {d.get("title") for d in await store.list_documents(service_domain_id=service_domain_id)}
            for spec in item["docs"]:
                title = spec["title"]
                if title in existing:
                    print(f"[skip] {service_domain_id} {title}")
                    continue
                fp = tmp_dir / f"{title}.md"
                fp.write_text(spec["content"], encoding="utf-8")
                try:
                    doc = await container.indexer.ingest(str(fp), service_domain_id=service_domain_id, uploaded_by="seed_demo")
                    await store.update_document(doc["_id"], {
                        "status": spec["status"],
                        "pipeline_stages": [
                            {"key": "upload", "name": "upload", "done": True},
                            {"key": "parse", "name": "parse", "done": True},
                            {"key": "clean", "name": "clean", "done": True},
                            {"key": "chunk", "name": "chunk", "done": True, "detail": f"{doc.get('chunk_count', 0)} chunks"},
                            {"key": "metadata", "name": "metadata", "done": True, "detail": doc.get("doc_type", "runbook")},
                            {"key": "vectorize", "name": "vectorize", "done": doc.get("vector_status") == "ready"},
                            {"key": "index", "name": "index", "done": doc.get("vector_status") == "ready"},
                            {"key": "relations", "name": "cross-domain relations", "done": True, "detail": "seed"},
                        ],
                    })
                    print(f"[doc] {service_domain_id} {title} status={spec['status']}")
                except Exception as exc:  # noqa: BLE001
                    print(f"[failed] {service_domain_id} {title}: {exc}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


async def seed_review_orders(container) -> None:
    store = container.store
    for item in SERVICE_DATA:
        service_domain_id = item["service_domain_id"]
        order_id = f"review_{service_domain_id}_seed"
        if await store.get_review_order(order_id) is not None:
            continue
        qa_pairs = [{
            "question": q["question"], "expected": q["expected"], "answer": q["answer"],
            "citations": [], "confidence": 0.8, "verdict": None, "correct": None, "correction": "",
        } for q in item["review_qa"]]
        await store.insert_review_order({
            "_id": order_id,
            "service_domain_id": service_domain_id,
            "doc_id": "",
            "doc_title": item["skill"]["name"] + " · seed review",
            "status": "pending",
            "qa_pairs": qa_pairs,
            "total": len(qa_pairs),
            "correct": 0,
            "accuracy": None,
            "created_at": _now(),
            "reviewed_at": None,
            "reviewed_by": None,
        })
        print(f"[review] {service_domain_id}: {len(qa_pairs)} questions")


async def seed_badcases_and_skills(container) -> None:
    store = container.store
    for item in SERVICE_DATA:
        service_domain_id = item["service_domain_id"]
        skill_spec = item["skill"]

        for i, bc in enumerate(item["badcases"]):
            await store.upsert("feedback", {
                "_id": f"fb_{service_domain_id}_{i}",
                "session_id": "",
                "user_id": "engineer",
                "query": bc["query"],
                "answer": bc["bad_answer"],
                "kind": "explicit",
                "signal": bc["signal"],
                "detail": {"root_cause": "retrieval" if bc["signal"] == "down" else "generation", "rule": bc["rule"], "service_domain_id": service_domain_id},
                "consumed": False,
                "created_at": _now(),
            })
            trace_id = f"trace_{service_domain_id}_bad_{i}"
            if await store.get("traces", trace_id) is None:
                await store.upsert("traces", {
                    "_id": trace_id,
                    "session_id": "",
                    "user_id": "engineer",
                    "query": bc["query"],
                    "answer": bc["bad_answer"],
                    "intent": {"type": "incident_triage", "services": [service_domain_id]},
                    "verification": {"passed": False, "score": 0.4, "issues": [bc["rule"]]},
                    "latency_ms": 1200,
                    "success": False,
                    "created_at": _now(),
                })

        good = item["review_qa"][0]
        await store.upsert("feedback", {
            "_id": f"fb_{service_domain_id}_up_0", "session_id": "", "user_id": "engineer",
            "query": good["question"], "answer": good["answer"], "kind": "explicit", "signal": "up",
            "detail": {}, "consumed": True, "created_at": _now(),
        })

        await store.upsert_skill({
            "_id": f"skill_{service_domain_id}_seed",
            "name": skill_spec["name"],
            "service_domain_id": service_domain_id,
            "scope": "service_domain",
            "trigger": {"intent_patterns": skill_spec["keywords"], "entities_required": ["matter"], "confidence_threshold": 0.75},
            "action": {"type": "workflow", "steps": [
                {"step": 1, "action": "extract_entity", "params": {"entity": "matter"}},
                {"step": 2, "action": "retrieve", "params": {"query": "{matter} runbook troubleshooting", "top_k": 5}},
                {"step": 3, "action": "generate", "params": {"template": "incident_triage"}},
            ]},
            "unique_rules": skill_spec["unique_rules"],
            "rubric_rules": [],
            "metrics": {"trigger_count": 0, "success_rate": 0.0, "avg_latency_ms": 0, "last_triggered": ""},
            "version": 1,
            "status": "active",
            "auto_generated": False,
            "created_by": "seed",
            "created_at": _now(),
        })
        print(f"[skill] {service_domain_id}: {skill_spec['name']}")


async def main() -> None:
    settings = get_settings()
    container = build_container(settings)
    if container.mongo is not None:
        await container.mongo.connect()
    if hasattr(container.session_store, "connect"):
        try:
            await container.session_store.connect()
        except Exception:
            pass

    print("== 1/3 seed service-domain demo runbooks ==")
    await seed_docs(container)
    print("\n== 2/3 seed review orders ==")
    await seed_review_orders(container)
    print("\n== 3/3 seed incident badcases and skills ==")
    await seed_badcases_and_skills(container)
    print("\nDone.")

    if container.mongo is not None:
        await container.mongo.close()


if __name__ == "__main__":
    asyncio.run(main())
