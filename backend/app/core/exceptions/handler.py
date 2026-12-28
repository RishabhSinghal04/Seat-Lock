from http import HTTPStatus
from typing import Any

from app.core.exceptions.base import AppError
from app.core.logging_config import get_logger
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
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

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields: list[dict[str, str | Any]] = [
            {
                "field": ".".join(str(part) for part in err["loc"] if part != "body")
                or None,
                "message": str(err["msg"]).removeprefix("Value error, "),
                "type": err["type"],
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            content={
                "error": "Validation failed",
                "code": 422,
                "path": request.url.path,
                "extra": {"fields": fields},
            },
        )
