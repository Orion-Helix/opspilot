"""OpsPilot后端入口（FastAPI）。"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import generate_latest
from starlette.responses import Response

from app.api.router import api_router, root_router
from app.config import get_settings
from app.deps import build_container
from app.utils.logging import get_logger, setup_logging
from app.loop.default_skills import seed_default_skills

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings.log_level)
    container = build_container(settings)
    app.state.container = container

    # 连接外部依赖（memory 模式跳过）
    if container.mongo is not None:
        try:
            await container.mongo.connect()
        except Exception as exc:  # noqa: BLE001
            if settings.full_stack:
                raise
            logger.error("MongoDB 连接失败: %s", exc)
    if hasattr(container.session_store, "connect"):
        try:
            await container.session_store.connect()
        except Exception as exc:  # noqa: BLE001
            if settings.full_stack:
                raise
            logger.warning("Redis 连接失败(%s)，会话回退内存", exc)

    # 种子默认 Rules / Hooks
    await container.rule_engine.seed_defaults()
    await container.hook_engine.seed_defaults()
    seeded_skills = await seed_default_skills(container.store)
    if seeded_skills:
        logger.info("已创建 %d 个可执行基线 Skills", seeded_skills)

    # 种子账号（工程师/管理员）
    await container.auth.seed_users()
    if settings.local_demo:
        from app.local_demo import bootstrap
        await bootstrap(container)

    # 回填服务域 Loop 阶段与审核统计字段（兼容旧数据）
    await _backfill_service_domains(container)

    # 重建内存检索索引（BM25 + 向量）：MongoDB 中已入库的文档可跨进程/重启被检索
    try:
        chunks = await container.store.list_active_chunks()
        if chunks and settings.local_demo:
            logger.info("演示手册已建立索引，共 %d 个片段", len(chunks))
        elif chunks:
            for c in chunks:
                container.bm25.add(c)
            # 共享 Mongo 向量库已持久化，无需每个 Pod 启动时重复嵌入全量文档。
            if settings.vector_backend != "mongo":
                texts = [c["content"] for c in chunks]
                vectors = await container.embeddings.embed(texts)
                for c, v in zip(chunks, vectors):
                    await container.vector_store.add(
                        c["embedding_id"],
                        v,
                        {"doc_id": c["doc_id"], "service_domain_id": c["service_domain_id"], "chunk_index": c["chunk_index"]},
                    )
            logger.info("重建检索索引完成: %d chunks (BM25 + 向量)", len(chunks))
        else:
            logger.info("无已入库文档，跳过检索索引重建")
    except Exception as exc:  # noqa: BLE001
        logger.warning("重建检索索引失败(%s)，检索可能不完整", exc)

    logger.info("%s 启动完成 (storage=%s)", settings.app_name, settings.storage_mode)
    if settings.local_demo:
        import asyncio
        from app.local_demo import worker
        task = asyncio.create_task(worker(container))
    try:
        yield
    finally:
        if settings.local_demo:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    # 关闭
    if container.mongo is not None:
        await container.mongo.close()
    if hasattr(container.session_store, "close"):
        await container.session_store.close()
    await container.pi_runtime.close()
    logger.info("应用已关闭")


async def _backfill_service_domains(container) -> None:
    """为已存在的服务域补充 loop_phase / review_stats / fade_out 字段（幂等）。"""
    from datetime import datetime, timezone

    try:
        for service in await container.store.list_service_domains():
            changed = False
            if "loop_phase" not in service:
                service["loop_phase"] = "human_in_loop"
                changed = True
            if "review_stats" not in service:
                service["review_stats"] = {"total": 0, "correct": 0, "accuracy": 0.0}
                changed = True
            if "admin_users" not in service:
                service["admin_users"] = []
                changed = True
            if changed:
                service["updated_at"] = datetime.now(timezone.utc).isoformat()
                await container.store.upsert_service_domain(service)
        logger.info("服务域 Loop 阶段字段回填完成")
    except Exception as exc:  # noqa: BLE001
        logger.warning("服务域字段回填失败: %s", exc)


settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

# CORS：显式来源列表；通配符来源不允许携带凭据（浏览器规范）
_cors_origins = settings.cors_origin_list
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials="*" not in _cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(root_router)
app.include_router(api_router)

if settings.local_demo:
    from app.local_demo import demo_router
    app.include_router(demo_router)
    if settings.full_stack:
        from app.api.routes.lab_v2 import router as lab_router
        app.include_router(lab_router)
        from app.api.routes.lab_v3 import router as lab_v3_router
        app.include_router(lab_v3_router)
        from app.api.routes.lab_v4 import router as lab_v4_router
        app.include_router(lab_v4_router)


@app.get("/metrics")
async def metrics():
    return Response(content=generate_latest(), media_type="text/plain; version=0.0.4")


@app.get("/")
async def index():
    return {"app": settings.app_name, "docs": "/docs", "health": "/healthz"}
