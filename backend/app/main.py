from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.admin.router import router as admin_router
from app.api.h5.router import router as h5_router
from app.api.wechat_notify import router as wechat_notify_router
from app.config import get_settings
from app.core.cache import get_cache
from app.core.locks import get_lock_backend
from app.core.scheduler import create_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.validate_safety()
    settings.ensure_dirs()

    scheduler = None
    if settings.enable_scheduler:
        scheduler = create_scheduler()
        scheduler.start()
        logger.info("APScheduler started (pay_mode=%s, env=%s)", settings.effective_pay_mode, settings.app_env)

    yield

    if scheduler is not None:
        scheduler.shutdown(wait=False)
    await get_cache().close()
    await get_lock_backend().close()


def create_app() -> FastAPI:
    settings = get_settings()
    settings.ensure_dirs()

    app = FastAPI(
        title="方寸集物 H5 套餐商城 API",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(h5_router, prefix="/api", tags=["H5"])
    app.include_router(wechat_notify_router, prefix="/api", tags=["WechatPay"])
    app.include_router(admin_router, prefix="/api", tags=["Admin"])

    app.mount("/uploads", StaticFiles(directory=settings.upload_dir, html=False), name="uploads")

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        detail = {
            "anonymous_login": "设备标识或推广链接参数无效",
            "upload_h5_pay_proof": "请选择一张付款截图上传",
            "claim_h5_paid": "付款渠道仅支持微信或支付宝",
            "admin_confirm_paid": "流水号最多可填写 128 个字符",
            "admin_reject_paid": "请填写 1 至 255 个字符的驳回原因",
            "update_admin_payment_settings": "收款码地址或付款提示无效，付款提示最多可填写 500 个字符",
        }.get(getattr(request.scope.get("route"), "name", None))
        if detail:
            return JSONResponse(status_code=422, content={"detail": detail})
        return await request_validation_exception_handler(request, exc)

    @app.get("/api/health")
    async def health() -> dict:
        return {
            "status": "ok",
            "env": settings.app_env,
            "mock_mode": settings.effective_pay_mode == "mock",
            "pay_mode": settings.effective_pay_mode,
        }

    return app


app = create_app()
