from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from starlette.types import Lifespan

from app.api.deps import wire_dependencies
from app.api.v1.demo import create_demo_router
from app.api.v1.router import v1_router
from app.container import Container, build_container
from app.core.config import Config, get_config
from app.core.database import (
    EngineConfiguration,
    check_connection,
    create_engine,
    create_session_maker,
)
from app.core.exceptions.handler import register_exception_handlers
from app.core.logging_config import get_logger, setup_logging
from app.core.rate_limit import setup_rate_limiting
from app.core.security import PasswordService

logger = get_logger(__name__)


def create_lifespan(engine: AsyncEngine) -> Lifespan[FastAPI]:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None, Any]:
        try:
            try:
                await check_connection(engine)
            except SQLAlchemyError:
                logger.exception("database unreachable at startup")
            logger.info("app started")
            yield
            logger.info("app closed")
        finally:
            await engine.dispose()

    return lifespan


def register_middleware(app: FastAPI, config: Config) -> None:
    origins: list[str] = [config.ALLOWED_ORIGIN] if config.ALLOWED_ORIGIN else []
    headers: list[str] = ["Authorization", "Content-Type"]
    if config.EMAIL_DEMO_ENABLED:
        origins += config.DEMO_ORIGINS
        headers += ["HX-Request", "HX-Target", "HX-Trigger", "HX-Current-URL"]
    if not origins:
        return
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=headers,
    )


def create_engine_and_session_maker(
    config: Config,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    engine: AsyncEngine = create_engine(
        EngineConfiguration(
            db_url=config.DB_URL,
            echo=config.DB_ECHO,
            pool_size=config.DB_POOL_SIZE,
            max_overflow=config.DB_MAX_OVERFLOW,
            pool_recycle=config.DB_POOL_RECYCLE_SECONDS,
        )
    )
    session_maker: async_sessionmaker[AsyncSession] = create_session_maker(engine)
    return engine, session_maker


def create_app(config: Config | None = None) -> FastAPI:
    cfg: Config = config or get_config()
    setup_logging(
        level=cfg.log_level,
        file_path=cfg.LOG_FILE_PATH,
        backup_count=cfg.LOG_BACKUP_COUNT,
    )

    engine, session_maker = create_engine_and_session_maker(cfg)
    container: Container = build_container(
        config=cfg, session_maker=session_maker, password_service=PasswordService()
    )
    app = FastAPI(lifespan=create_lifespan(engine), version="0.0.1", title="SeatLock")

    setup_rate_limiting(app)
    register_middleware(app, cfg)
    app.include_router(v1_router, prefix="/v1")
    if container.demo_inbox is not None:
        app.include_router(create_demo_router(container.demo_inbox), prefix="/v1")

    wire_dependencies(app, container=container)
    register_exception_handlers(app)
    return app
