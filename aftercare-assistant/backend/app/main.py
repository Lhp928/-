"""应用入口：创建应用、注册路由 / 异常处理 / 中间件。

启动：``uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000``
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.exception_handlers import register_exception_handlers
from app.api.middleware import RequestContextMiddleware
from app.api.contract import error_responses
from app.api.routers import confirm, exports, extractions, files, health, items, settings as settings_router
from app.application.container import build_container
from app.core.config import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    container = build_container(settings)
    settings = container.settings

    app = FastAPI(
        title="售后有据 API",
        version="1.0.0",
        description="售后有据（Aftercare）前后端接口契约实现。",
    )
    app.state.container = container
    register_exception_handlers(app)
    app.add_middleware(RequestContextMiddleware, settings=settings)

    if settings.frontend_origin:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[settings.frontend_origin],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    prefix = settings.api_prefix
    common_errors = error_responses(400, 401, 403, 404, 422, 429, 500)
    app.include_router(health.router, prefix=prefix, responses=common_errors)
    app.include_router(items.router, prefix=prefix, responses=common_errors)
    app.include_router(files.router, prefix=prefix, responses=common_errors)
    app.include_router(extractions.router, prefix=prefix, responses=common_errors)
    app.include_router(confirm.router, prefix=prefix, responses=common_errors)
    app.include_router(exports.router, prefix=prefix, responses=common_errors)
    app.include_router(settings_router.router, prefix=prefix, responses=common_errors)
    return app
