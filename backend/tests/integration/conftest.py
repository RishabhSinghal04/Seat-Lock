import asyncio
import typing
from collections.abc import Callable, Generator
from typing import Any

import pytest
from app.core.config import Config, ConfigTest
from app.models import Base
from sqlalchemy import Connection, NullPool, make_url
from sqlalchemy.engine.url import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.asyncio.engine import AsyncEngine, AsyncTransaction
from sqlalchemy.ext.asyncio.session import AsyncSession


async def _run_ddl(url: str, action: Callable[[Connection], None]) -> None:
    engine: AsyncEngine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(action)
    finally:
        await engine.dispose()


@pytest.fixture(scope="session")
def settings() -> ConfigTest:
    return ConfigTest()


@pytest.fixture(scope="session", autouse=True)
def database_schema(settings: Config) -> Generator[None, Any]:
    url: str = settings.DB_URL.get_secret_value()
    target: URL = make_url(url)
    if "test" not in (make_url(url).database or ""):
        raise RuntimeError("refusing to drop tables: database name must contain 'test'")
    try:
        asyncio.run(_run_ddl(url, Base.metadata.drop_all))
        asyncio.run(_run_ddl(url, Base.metadata.create_all))
    except (OSError, SQLAlchemyError) as exc:
        pytest.exit(
            f"PostgreSQL is not reachable at {target.render_as_string(hide_password=True)}: {exc}",
            returncode=2,
        )
    yield
    asyncio.run(_run_ddl(url, Base.metadata.drop_all))


@pytest.fixture(scope="session")
async def engine(settings: Config) -> AsyncEngine:
    return create_async_engine(
        url=settings.DB_URL.get_secret_value(), poolclass=NullPool
    )


@pytest.fixture
async def session(engine: AsyncEngine) -> typing.AsyncGenerator[AsyncSession, Any]:
    async with engine.connect() as connection:
        transaction: AsyncTransaction = await connection.begin()
        session_maker: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=engine,
            expire_on_commit=False,
            autoflush=False,
            join_transaction_mode="create_savepoint",
        )
        async with session_maker() as session_factory:
            yield session_factory
        await transaction.rollback()
