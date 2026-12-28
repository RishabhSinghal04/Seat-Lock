from dataclasses import dataclass

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.asyncio.engine import AsyncEngine

from app.core.logging_config import get_logger

logger = get_logger(__name__)
type SessionMaker = async_sessionmaker[AsyncSession]


@dataclass(frozen=True, slots=True, kw_only=True)
class EngineConfiguration:
    db_url: SecretStr
    echo: bool
    pool_size: int
    max_overflow: int
    pool_recycle: int
    pool_pre_ping: bool = True
    hide_parameters: bool = True


def create_engine(config: EngineConfiguration) -> AsyncEngine:
    logger.debug("creating database engine")
    return create_async_engine(
        url=config.db_url.get_secret_value(),
        echo=config.echo,
        pool_size=config.pool_size,
        max_overflow=config.max_overflow,
        pool_recycle=config.pool_recycle,
        pool_pre_ping=config.pool_pre_ping,
        hide_parameters=config.hide_parameters,
    )


async def check_connection(engine: AsyncEngine) -> None:
    logger.debug("checking database connection")
    async with engine.connect() as connection:
        await connection.execute(select(1))


def create_session_maker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
