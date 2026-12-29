from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, FastAPI, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.container import Container
from app.core.config import Config
from app.core.database import SessionMaker
from app.core.enums import TokenType
from app.core.exceptions.auth import InvalidTokenError
from app.core.security import PasswordService, TokenHasher, is_token_stale
from app.models import User
from app.repositories.token import OneTimeTokenRepository, RefreshTokenRepository
from app.repositories.user import UserRepository
from app.schemas import TokenPayload
from app.services.auth import AuthService
from app.services.mailer import EmailSender
from app.services.notifications import EmailCodeNotifier
from app.services.session import SessionService
from app.services.token import TokenService
from app.services.verification import CodeNotifier, VerificationService


def wire_dependencies(app: FastAPI, *, container: Container) -> None:
    app.state.container = container


async def no_store(response: Response) -> None:
    """Avoid caching any responses that carry tokens."""
    response.headers["Cache-Control"] = "no-store"


# -- Container and configuration --
async def get_container(request: Request) -> Container:
    container: Container | None = getattr(request.app.state, "container", None)
    if container is None:
        raise RuntimeError("Application container is not configured.")
    return container


ContainerDep = Annotated[Container, Depends(get_container)]


async def get_configuration(container: ContainerDep) -> Config:
    return container.config


ConfigurationDep = Annotated[Config, Depends(get_configuration)]


# -- Database --
async def get_session_maker(container: ContainerDep) -> SessionMaker:
    return container.session_maker


async def get_db_session(
    session_maker: Annotated[SessionMaker, Depends(get_session_maker)],
) -> AsyncGenerator[AsyncSession, None]:
    async with session_maker() as session:
        yield session


DBSessionDep = Annotated[AsyncSession, Depends(get_db_session)]


# -- Long-lived components (built once in the container) --
async def get_password_service(container: ContainerDep) -> PasswordService:
    return container.password_service


PasswordServiceDep = Annotated[PasswordService, Depends(get_password_service)]


async def get_email_sender(container: ContainerDep) -> EmailSender:
    return container.mailer


EmailSenderDep = Annotated[EmailSender, Depends(get_email_sender)]


async def get_token_service(container: ContainerDep) -> TokenService:
    return container.token_service


TokenServiceDep = Annotated[TokenService, Depends(get_token_service)]


async def get_token_hasher(container: ContainerDep) -> TokenHasher:
    return container.token_hasher


TokenHasherDep = Annotated[TokenHasher, Depends(get_token_hasher)]


# -- Per-request repositories --
async def get_one_time_token_repository(
    session: DBSessionDep,
) -> OneTimeTokenRepository:
    return OneTimeTokenRepository(session)


OneTimeTokenRepositoryDep = Annotated[
    OneTimeTokenRepository, Depends(get_one_time_token_repository)
]


async def get_refresh_token_repository(session: DBSessionDep) -> RefreshTokenRepository:
    return RefreshTokenRepository(session)


RefreshTokenRepositoryDep = Annotated[
    RefreshTokenRepository, Depends(get_refresh_token_repository)
]


async def get_code_notifier(mailer: EmailSenderDep) -> CodeNotifier:
    return EmailCodeNotifier(mailer)


CodeNotifierDep = Annotated[CodeNotifier, Depends(get_code_notifier)]


async def get_user_repository(session: DBSessionDep) -> UserRepository:
    return UserRepository(session)


UserRepositoryDep = Annotated[UserRepository, Depends(get_user_repository)]


# -- Per-request services --
async def get_verification_service(
    session: DBSessionDep,
    tokens: OneTimeTokenRepositoryDep,
    notifier: CodeNotifierDep,
    hasher: TokenHasherDep,
) -> VerificationService:
    return VerificationService(session, tokens, notifier, hasher)


VerificationServiceDep = Annotated[
    VerificationService, Depends(get_verification_service)
]


async def get_session_service(
    session: DBSessionDep,
    refresh_tokens: RefreshTokenRepositoryDep,
    users: UserRepositoryDep,
    tokens: TokenServiceDep,
    hasher: TokenHasherDep,
) -> SessionService:
    return SessionService(session, refresh_tokens, users, tokens, hasher)


SessionServiceDep = Annotated[SessionService, Depends(get_session_service)]


async def get_auth_service(
    session: DBSessionDep,
    users: UserRepositoryDep,
    verification: VerificationServiceDep,
    tokens: TokenServiceDep,
    session_service: SessionServiceDep,
    password_service: PasswordServiceDep,
) -> AuthService:
    return AuthService(
        session, users, verification, tokens, session_service, password_service
    )


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]

_bearer = HTTPBearer(auto_error=False, bearerFormat="JWT")
CredentialsDep = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


def _user_from_token(expected_type: TokenType):
    async def dependency(
        credentials: CredentialsDep, tokens: TokenServiceDep, users: UserRepositoryDep
    ) -> User:
        if credentials is None:
            raise InvalidTokenError()
        payload: TokenPayload = tokens.decode_token(
            credentials.credentials, expected_type
        )
        user: User | None = await users.get_by_id(payload.user_id)
        if (
            user is None
            or not user.is_active
            or is_token_stale(payload.issued_at, user.password_changed_at)
        ):
            raise InvalidTokenError()
        return user

    return dependency


get_current_user = _user_from_token(TokenType.ACCESS)
get_setup_user = _user_from_token(TokenType.SETUP)
CurrentUserDep = Annotated[User, Depends(get_current_user)]
SetupUserDep = Annotated[User, Depends(get_setup_user)]
