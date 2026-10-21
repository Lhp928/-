"""Local single-user credential settings; never return a credential."""

from ipaddress import ip_address

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import get_container, get_current_user
from app.api.response import envelope
from app.api.contract import error_responses
from app.application.container import Container
from app.core import errors
from app.schemas.common import Envelope
from app.schemas.settings import OcrKeyRequest, OcrKeyStatus

router = APIRouter(prefix="/settings", tags=["本机设置"])


def local_settings_access(request: Request, response: Response, container: Container = Depends(get_container),
                          user_id: str = Depends(get_current_user)) -> None:
    response.headers["Cache-Control"] = "no-store"
    settings = container.settings
    host = None
    try:
        host = request.url.hostname
        local_client = request.client is not None and ip_address(request.client.host).is_loopback
        local_host = host == "localhost" or (host is not None and ip_address(host).is_loopback)
    except ValueError:
        local_client, local_host = False, False
    if not local_client or not local_host or settings.dev_user_id is None or user_id != settings.dev_user_id:
        raise errors.forbidden("此设置仅供本机单用户开发模式使用。")
    origin = request.headers.get("Origin")
    allowed = {"http://127.0.0.1:5173", "http://localhost:5173", "http://[::1]:5173",
               str(request.base_url).rstrip("/")}
    if settings.frontend_origin:
        allowed.add(settings.frontend_origin.rstrip("/"))
    if (request.method != "GET" and origin is None) or (origin is not None and origin not in allowed):
        raise errors.forbidden("密钥设置请求来源不被允许，请从本机应用页面操作。")


@router.get("/ocr-key", response_model=Envelope[OcrKeyStatus], operation_id="getOcrKeyStatus",
            dependencies=[Depends(local_settings_access)])
def get_ocr_key(request: Request, container: Container = Depends(get_container)):
    return envelope(request, OcrKeyStatus(configured=container.credential_service.configured()))


@router.put("/ocr-key", response_model=Envelope[OcrKeyStatus], operation_id="setOcrKey",
            dependencies=[Depends(local_settings_access)], responses=error_responses(409, 413))
def set_ocr_key(request: Request, payload: OcrKeyRequest, container: Container = Depends(get_container)):
    configured = container.credential_service.set(payload.api_key.get_secret_value())
    return envelope(request, OcrKeyStatus(configured=configured))


@router.delete("/ocr-key", response_model=Envelope[OcrKeyStatus], operation_id="deleteOcrKey",
               dependencies=[Depends(local_settings_access)], responses=error_responses(409))
def delete_ocr_key(request: Request, container: Container = Depends(get_container)):
    return envelope(request, OcrKeyStatus(configured=container.credential_service.set(None)))
