from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core import Config, dispose_engine, get_config, init_engine, setup_logging
from app.core.exceptions.base import AppError

logger = structlog.get_logger(__name__)

config: Config = get_config()
setup_logging(
    level=config.log_level,
    file_path=config.LOG_FILE_PATH,
    backup_count=config.LOG_BACKUP_COUNT,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    logger.info("starting app")
    init_engine()
    yield
    await dispose_engine()
    logger.info("shutdown complete")


app = FastAPI(lifespan=lifespan, version="0.0.1", title="SeatLock")

if config.ALLOWED_ORIGIN:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[config.ALLOWED_ORIGIN],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        content={
            "error": exc.message,
            "code": exc.status_code,
            "path": request.url.path,
            "extra": exc.extra,
        },
        status_code=exc.status_code,
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error", path=request.url.path, method=request.method)
    return JSONResponse(
        {"error": "internal server error", "code": 500}, status_code=500
    )
