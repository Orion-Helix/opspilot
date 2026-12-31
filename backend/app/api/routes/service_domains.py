"""服务域管理接口。"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.schemas import ApiResponse, ServiceDomainCreate
from app.api.deps import require_admin, require_user, scope_service_domain
from app.utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/service-domains", tags=["service-domains"])


@router.get("", response_model=ApiResponse)
async def list_service_domains(request: Request, _: dict = Depends(require_user)):
    container = request.app.state.container
    return ApiResponse(data=await container.store.list_service_domains())


@router.post("", response_model=ApiResponse)
async def create_service_domain(body: ServiceDomainCreate, request: Request, user: dict = Depends(require_admin)):
    if scope_service_domain(user):
        raise HTTPException(status_code=403, detail="仅系统管理员可创建服务域")
    container = request.app.state.container
    now = datetime.now(timezone.utc).isoformat()
    service = {
        "_id": body.id,
        "name": body.name,
        "name_en": body.name_en,
        "category": body.category,
        "admin_users": body.admin_users,
        "agent_config": body.agent_config or {"model": "deepseek-v4-flash", "temperature": 0.1},
        "created_at": now,
        "updated_at": now,
    }
    await container.store.upsert_service_domain(service)
    return ApiResponse(data=service)


@router.get("/{service_domain_id}/conflicts", response_model=ApiResponse)
async def service_domain_conflicts(service_domain_id: str, request: Request, user: dict = Depends(require_admin)):
    container = request.app.state.container
    scope = scope_service_domain(user)
    if scope and scope != service_domain_id:
        raise HTTPException(status_code=403, detail="无权查看其它服务域的冲突")
    rels = await container.store.list_relations(relation_type="conflict", service_domain_id=service_domain_id)
    return ApiResponse(data=rels)
