from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from app.api.deps import (
    ConfigurationDep,
    ContainerDep,
    CurrentUserDep,
    DBSessionDep,
    PasswordServiceDep,
    SetupUserDep,
    get_token_service,
    get_user_repository,
    wire_dependencies,
)
from app.core.enums import TokenType
from app.core.exceptions.auth import InvalidTokenError
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

ISSUED_AT = datetime(2026, 1, 1, tzinfo=UTC)
AUTH = {"Authorization": "Bearer good"}


class FakeTokens:
    """Accepts only "good" and records which token type was asked for."""

    def __init__(self, user_id: UUID) -> None:
        self.user_id = user_id
        self.expected: list[TokenType] = []

    def decode_token(self, token: str, expected_type: TokenType) -> SimpleNamespace:
        if token != "good":
            raise InvalidTokenError()
        self.expected.append(expected_type)
        return SimpleNamespace(user_id=self.user_id, issued_at=ISSUED_AT)


class FakeUsers:
    def __init__(self, user: SimpleNamespace | None) -> None:
        self.user = user

    async def get_by_id(self, user_id: UUID) -> SimpleNamespace | None:
        return self.user if self.user and self.user.uid == user_id else None


def make_user(
    *, active: bool = True, changed_at: datetime | None = None
) -> SimpleNamespace:
    return SimpleNamespace(
        uid=uuid4(),
        is_active=active,
        password_changed_at=changed_at or ISSUED_AT - timedelta(days=1),
    )


def make_client(user: SimpleNamespace | None) -> tuple[TestClient, FakeTokens]:
    app = FastAPI()
    tokens = FakeTokens(user.uid if user else uuid4())
    app.dependency_overrides[get_token_service] = lambda: tokens
    app.dependency_overrides[get_user_repository] = lambda: FakeUsers(user)

    # Turn the auth error into a 401, without the real app's handlers.
    def unauthorized(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse({}, status_code=HTTPStatus.UNAUTHORIZED)

    app.add_exception_handler(InvalidTokenError, unauthorized)

    @app.get("/me")
    def me(current: CurrentUserDep) -> str:
        return str(current.uid)

    @app.get("/setup")
    def setup(current: SetupUserDep) -> str:
        return str(current.uid)

    return TestClient(app), tokens


@pytest.mark.parametrize(
    ("path", "token_type"),
    [("/me", TokenType.ACCESS), ("/setup", TokenType.SETUP)],
)
def test_valid_token_returns_the_user(path: str, token_type: TokenType) -> None:
    user = make_user()
    client, tokens = make_client(user)

    response = client.get(path, headers=AUTH)

    assert response.json() == str(user.uid)
    assert tokens.expected == [token_type]


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer bad"}],
)
def test_missing_or_bad_credentials_are_rejected(headers: dict[str, str]) -> None:
    client, _ = make_client(make_user())

    assert client.get("/me", headers=headers).status_code == HTTPStatus.UNAUTHORIZED


@pytest.mark.parametrize(
    "user",
    [
        None,  # deleted user
        make_user(active=False),
        make_user(changed_at=ISSUED_AT + timedelta(hours=1)),  # old token
    ],
    ids=["unknown", "inactive", "stale"],
)
def test_unusable_user_is_rejected(user: SimpleNamespace | None) -> None:
    client, _ = make_client(user)

    assert client.get("/me", headers=AUTH).status_code == HTTPStatus.UNAUTHORIZED


def test_wired_container_provides_components_and_closes_session() -> None:
    session = SimpleNamespace(closed=False)

    @asynccontextmanager
    async def session_maker() -> AsyncGenerator[SimpleNamespace]:
        try:
            yield session
        finally:
            session.closed = True

    container = SimpleNamespace(
        config=object(), password_service=object(), session_maker=session_maker
    )
    app = FastAPI()
    wire_dependencies(app, container=cast(Any, container))

    @app.get("/components")
    def components(
        config: ConfigurationDep,
        passwords: PasswordServiceDep,
        db: DBSessionDep,
    ) -> list[bool]:
        return [
            config is container.config,
            passwords is container.password_service,
            cast(Any, db) is session and not session.closed,
        ]

    assert TestClient(app).get("/components").json() == [True, True, True]
    assert session.closed


def test_unwired_app_fails_clearly() -> None:
    app = FastAPI()

    @app.get("/container")
    def read(_: ContainerDep) -> None: ...

    with pytest.raises(RuntimeError, match="not configured"):
        TestClient(app).get("/container")
