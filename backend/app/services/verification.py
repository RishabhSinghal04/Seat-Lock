from datetime import UTC, datetime, timedelta
from math import ceil
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import CODE_RESEND_COOLDOWN, CODE_TTL, MAX_CODE_ATTEMPTS
from app.core.enums import TokenPurpose
from app.core.exceptions.auth import (
    CodeResendTooSoonError,
    InvalidCodeError,
)
from app.core.logging_config import get_logger
from app.core.security import TokenHasher, generate_numeric_code
from app.models import OneTimeToken, User
from app.repositories.token import OneTimeTokenRepository

logger = get_logger(__name__)


class CodeNotifier(Protocol):
    async def send_code(
        self, *, to: str, code: str, purpose: TokenPurpose, ttl: timedelta
    ) -> None: ...


class VerificationService:
    def __init__(
        self,
        session: AsyncSession,
        tokens: OneTimeTokenRepository,
        notifier: CodeNotifier,
        hasher: TokenHasher,
        *,
        code_resend_cooldown: timedelta = CODE_RESEND_COOLDOWN,
        ttl: timedelta = CODE_TTL,
        max_attempts: int = MAX_CODE_ATTEMPTS,
    ) -> None:
        self._session: AsyncSession = session
        self._tokens: OneTimeTokenRepository = tokens
        self._notifier: CodeNotifier = notifier
        self._hasher: TokenHasher = hasher
        self._code_resend_cooldown: timedelta = code_resend_cooldown
        self._ttl: timedelta = ttl
        self._max_attempts: int = max_attempts

    async def issue(
        self, user: User, purpose: TokenPurpose, *, to: str | None = None
    ) -> None:
        now: datetime = datetime.now(UTC)
        last: datetime | None = await self._tokens.latest_created_at(user.uid, purpose)

        if last is not None and now - last < self._code_resend_cooldown:
            seconds: int = ceil(
                (self._code_resend_cooldown - (now - last)).total_seconds()
            )
            raise CodeResendTooSoonError(
                f"A code was sent recently. Please wait {seconds} seconds and try again.",
                extra={"retry_after_seconds": seconds},
            )
        code: str = generate_numeric_code()
        await self._tokens.invalidate_pending(user.uid, purpose, now)
        await self._tokens.add(
            OneTimeToken(
                user_id=user.uid,
                purpose=purpose,
                token_hash=self._hasher.hash(code),
                expires_at=now + self._ttl,
            )
        )
        await self._session.commit()
        await self._notifier.send_code(
            to=to or user.email, code=code, purpose=purpose, ttl=self._ttl
        )
        logger.info("code issued", user_id=user.uid, purpose=purpose)

    async def verify(self, user: User, code: str, purpose: TokenPurpose) -> None:
        now: datetime = datetime.now(UTC)
        token: OneTimeToken | None = await self._tokens.get_active(
            user.uid, purpose, now
        )
        if token is None or token.attempts >= self._max_attempts:
            raise InvalidCodeError()
        if not self._tokens.matches(token, self._hasher.hash(code)):
            token.attempts += 1
            if token.attempts >= self._max_attempts:
                token.invalidated_at = now
            await self._session.commit()
            raise InvalidCodeError()
        token.consumed_at = now
        await self._session.commit()
        logger.info("code verification successful", user_id=user.uid)
