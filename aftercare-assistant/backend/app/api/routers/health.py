"""健康检查。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_container
from app.api.response import envelope
from app.api.contract import error_responses
from app.application.container import Container
from app.schemas.common import Envelope, HealthData

router = APIRouter(tags=["P0 物品"])


@router.get("/health", response_model=Envelope[HealthData], operation_id="getHealth", responses=error_responses(503))
def health(request: Request, container: Container = Depends(get_container)) -> Envelope:
    container.health_service.check()
    return envelope(request, HealthData(status="ok", database="ok"))
