from http import HTTPStatus

from app.core.exceptions.base import AppError
from app.core.logging_config import get_logger
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

logger = get_logger(__name__)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        if exc.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR:
            logger.error(
                "server error", path=request.url.path, error=exc.message, exc_info=exc
            )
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
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "unhandled error",
            path=request.url.path,
            method=request.method,
            exc_info=exc,
        )
        return JSONResponse(
            content={"error": "internal server error", "code": 500},
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
        )
