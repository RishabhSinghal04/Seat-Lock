from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import Config
from app.core.security import PasswordService
from app.services import SMTPMailer

type SessionMaker = async_sessionmaker[AsyncSession]


class DependencyNotWiredError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Dependency not wired; build the app with create_app().")


def get_configuration() -> Config:
    raise DependencyNotWiredError()


def get_session_maker() -> SessionMaker:
    raise DependencyNotWiredError()


def get_password_service() -> PasswordService:
    raise DependencyNotWiredError()


def get_current_user():
    """Future implementation"""


async def get_db_session(
    session_maker: Annotated[SessionMaker, Depends(get_session_maker)],
) -> AsyncGenerator[AsyncSession, None]:
    async with session_maker() as session:
        yield session


PasswordServiceDep = Annotated[PasswordService, Depends(get_password_service)]
ConfigurationDep = Annotated[Config, Depends(get_configuration)]
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


def get_mailer(config: ConfigurationDep) -> SMTPMailer:
    return SMTPMailer(config)


def wire_dependencies(
    app: FastAPI,
    *,
    config: Config,
    session_maker: SessionMaker,
    password_service: PasswordService,
) -> None:
    app.dependency_overrides[get_configuration] = lambda: config
    app.dependency_overrides[get_session_maker] = lambda: session_maker
    app.dependency_overrides[get_password_service] = lambda: password_service
