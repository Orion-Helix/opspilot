"""导入 runbook_files 下的示例Runbook 文档。

目录名 → 服务域 id 映射；递归查找 pdf/docx/md/txt/html。
用法：python -m scripts.ingest_runbook_files [--base ../runbook_files]
"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from app.config import get_settings
from app.deps import build_container

# 目录名（或关键词）→ service_domain_id 映射
SERVICE_MAP = {
    "kubernetes": "service_k8s",
    "database": "service_db",
    "network": "service_network",
    "storage": "service_storage",
    "security": "service_security",      # 安全与 IAM（已合并，无独立安全与 IAM）
    "release": "service_release",
    "application": "service_app",
    "iam": "service_security",
}

SUFFIXES = {".pdf", ".docx", ".doc", ".md", ".markdown", ".txt", ".html", ".htm"}

# 候选目录（按优先级）：本地 backend/ 目录、Docker 容器内 /app、compose 挂载点
BASE_CANDIDATES = ["../runbook_files", "/app/runbook_files", "runbook_files"]


def resolve_base(explicit: str | None) -> Path:
    """解析示例文档根目录：优先显式指定，否则取第一个存在的候选路径。"""
    if explicit:
        p = Path(explicit)
        if p.exists():
            return p.resolve()
        print(f"警告: 指定目录不存在，尝试候选路径: {explicit}")
    for cand in BASE_CANDIDATES:
        p = Path(cand)
        if p.exists():
            return p.resolve()
    return Path(explicit or BASE_CANDIDATES[0]).resolve()


def resolve_service(path: Path) -> str:
    for part in path.parts:
        for key, service_domain_id in SERVICE_MAP.items():
            if key in part:
                return service_domain_id
    return "service_all"


async def main(base: str) -> None:
    base_path = resolve_base(base or None)
    if not base_path.exists():
        print(f"目录不存在: {base_path}（可显式指定 --base，如 --base /app/runbook_files）")
        return

    settings = get_settings()
    container = build_container(settings)
    if container.mongo is not None:
        await container.mongo.connect()
    if hasattr(container.session_store, "connect"):
        try:
            await container.session_store.connect()
        except Exception:
            pass

    files = [p for p in base_path.rglob("*") if p.is_file() and p.suffix.lower() in SUFFIXES]
    print(f"发现 {len(files)} 个文档待导入")

    ok, fail = 0, 0
    for fp in files:
        service_domain_id = resolve_service(fp)
        try:
            doc = await container.indexer.ingest(fp, service_domain_id=service_domain_id, uploaded_by="seed")
            await container.conflict_detector.run_for_document(doc)
            print(f"[ok] {fp.name} -> {service_domain_id} ({doc['chunk_count']} chunks)")
            ok += 1
        except Exception as exc:  # noqa: BLE001
            print(f"[fail] {fp.name}: {exc}")
            fail += 1

    print(f"完成: 成功 {ok}，失败 {fail}")
    if container.mongo is not None:
        await container.mongo.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="", help="示例文档根目录（默认自动探测 ../runbook_files 或 /app/runbook_files）")
    args = parser.parse_args()
    asyncio.run(main(args.base))
