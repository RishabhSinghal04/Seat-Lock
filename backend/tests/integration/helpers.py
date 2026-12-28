from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID, uuid4

from app.core.enums import TokenPurpose
from app.core.security import TokenHasher
from app.models import OneTimeToken, User
from app.repositories.token import OneTimeTokenRepository
from app.repositories.user import UserRepository
from app.services.auth import AuthService
from app.services.verification import VerificationService
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

TEST_HASHER = TokenHasher(b"t" * 32)
PASSWORD = "Str0ng!Passw0rd"


def unique_email() -> str:
    # Unique per call, so tests never collide even if rows leak between tests.
    return f"user-{uuid4().hex[:12]}@example.com"


def wrong_code(code: str) -> str:
    return "000000" if code != "000000" else "111111"


def data(**fields: Any) -> Any:
    """Stand-in for request schemas: the services only read attributes."""
    return SimpleNamespace(**fields)


async def make_user(
    session: AsyncSession,
    *,
    email: str | None = None,
    password: str | None = None,
    verified: bool = False,
    active: bool = True,
) -> User:
    user = User(
        email=email or unique_email(),
        password_hash=f"fake${password}" if password else None,
    )
    user.is_active = active
    if verified or password:
        user.email_verified_at = datetime.now(UTC)
    session.add(user)
    await session.flush()
    return user


@dataclass
class Sent:
    to: str
    code: str
    purpose: TokenPurpose


class RecordingNotifier:
    """Fake e-mail boundary: captures the plaintext code (the DB only stores its hash)."""

    def __init__(self) -> None:
        self.sent: list[Sent] = []
        self.fail_with: Exception | None = None

    async def send_code(
        self, *, to: str, code: str, purpose: TokenPurpose, ttl: timedelta
    ) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append(Sent(to, code, purpose))

    @property
    def last_code(self) -> str:
        return self.sent[-1].code


class FakeSessions:
    """Stands in for SessionService: records revocations, returns predictable tokens."""

    def __init__(self) -> None:
        self.revoked: list[UUID] = []

    async def start(self, user: User) -> SimpleNamespace:
        return SimpleNamespace(
            access_token=f"access:{user.uid}", refresh_token=f"refresh:{user.uid}"
        )

    async def revoke_all(self, user_id: UUID) -> None:
        self.revoked.append(user_id)


class FakePasswords:
    dummy_hash = "fake$dummy"

    async def hash(self, password: SecretStr) -> str:
        return f"fake${password.get_secret_value()}"

    async def verify(self, *, hashed: str, password: SecretStr) -> bool:
        return hashed == f"fake${password.get_secret_value()}"


class FakeTokens:
    def create_setup_token(self, user_id: UUID) -> SimpleNamespace:
        return SimpleNamespace(token=f"setup:{user_id}")

    def create_access_token(self, user_id: UUID) -> SimpleNamespace:
        return SimpleNamespace(token=f"access:{user_id}")

    def create_refresh_token(self, user_id: UUID) -> SimpleNamespace:
        return SimpleNamespace(token=f"refresh:{user_id}")


def build_verification(
    session: AsyncSession,
    notifier: RecordingNotifier,
    hasher: TokenHasher = TEST_HASHER,
    *,
    ttl: timedelta = timedelta(minutes=10),
    max_attempts: int = 5,
    cooldown: timedelta = timedelta(0),  # tests that need it opt in
) -> VerificationService:
    return VerificationService(
        session,
        OneTimeTokenRepository(session),
        notifier,
        hasher,
        ttl=ttl,
        max_attempts=max_attempts,
        code_resend_cooldown=cooldown,
    )


def build_auth(
    session: AsyncSession,
    *,
    cooldown: timedelta = timedelta(0),
    sessions: FakeSessions | None = None,
) -> tuple[AuthService, RecordingNotifier]:
    notifier = RecordingNotifier()
    service = AuthService(
        session,
        UserRepository(session),
        build_verification(session, notifier, cooldown=cooldown),
        cast(Any, FakeTokens()),
        cast(Any, sessions or FakeSessions()),
        cast(Any, FakePasswords()),
    )
    return service, notifier


async def count_pending_tokens(session: AsyncSession, user_id: UUID) -> int:
    """Codes that could still be used: not consumed, not invalidated (expiry ignored)."""
    count: int | None = await session.scalar(
        select(func.count())
        .select_from(OneTimeToken)
        .where(
            OneTimeToken.user_id == user_id,
            OneTimeToken.consumed_at.is_(None),
            OneTimeToken.invalidated_at.is_(None),
        )
    )
    return count or 0
