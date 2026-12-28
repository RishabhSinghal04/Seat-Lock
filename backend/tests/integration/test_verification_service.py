from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.core.enums import TokenPurpose
from app.core.exceptions.auth import CodeResendTooSoonError, InvalidCodeError
from app.core.exceptions.base import JSONValue
from app.core.exceptions.email import EmailDeliveryError
from app.models import OneTimeToken, User
from app.repositories.token import OneTimeTokenRepository
from app.services.verification import VerificationService
from sqlalchemy.ext.asyncio import AsyncSession
from tests.integration.helpers import (
    TEST_HASHER,
    RecordingNotifier,
    build_verification,
    count_pending_tokens,
    make_user,
    wrong_code,
)

LOGIN = TokenPurpose.LOGIN


async def _issued(
    session: AsyncSession, purpose: TokenPurpose = LOGIN, **overrides: Any
) -> tuple[VerificationService, RecordingNotifier, User, str]:
    user: User = await make_user(session, verified=True)
    notifier = RecordingNotifier()
    service: VerificationService = build_verification(session, notifier, **overrides)
    await service.issue(user, purpose)
    return service, notifier, user, notifier.last_code


async def _active(session: AsyncSession, user: User) -> OneTimeToken | None:
    return await OneTimeTokenRepository(session).get_active(
        user.uid, LOGIN, datetime.now(UTC)
    )


async def test_issue_sends_the_code_and_stores_only_its_hash(
    session: AsyncSession,
) -> None:
    _, notifier, user, code = await _issued(session)
    assert notifier.sent[0].to == user.email
    assert len(code) == 6 and code.isdigit()
    token: OneTimeToken | None = await _active(session, user)
    assert token is not None
    assert token.token_hash == TEST_HASHER.hash(code)
    assert token.token_hash != code
    assert token.expires_at > datetime.now(UTC)


async def test_issue_can_target_another_address(session: AsyncSession) -> None:
    user: User = await make_user(session, verified=True)
    notifier = RecordingNotifier()
    await build_verification(session, notifier).issue(
        user, TokenPurpose.EMAIL_CHANGE, to="new@example.com"
    )
    assert notifier.sent[0].to == "new@example.com"


async def test_cooldown_blocks_a_quick_resend(session: AsyncSession) -> None:
    service, notifier, user, _ = await _issued(session, cooldown=timedelta(seconds=60))
    with pytest.raises(CodeResendTooSoonError) as err:
        await service.issue(user, LOGIN)
    retry_after: JSONValue = err.value.extra["retry_after_seconds"]
    assert isinstance(retry_after, int) and not isinstance(retry_after, bool)
    assert 1 <= retry_after <= 60
    assert len(notifier.sent) == 1


async def test_code_is_persisted_even_if_sending_fails(session: AsyncSession) -> None:
    user: User = await make_user(session, verified=True)
    notifier = RecordingNotifier()
    notifier.fail_with = EmailDeliveryError()
    with pytest.raises(EmailDeliveryError):
        await build_verification(session, notifier).issue(user, LOGIN)
    assert await _active(session, user) is not None  # committed BEFORE sending


async def test_a_correct_code_is_consumed_once(session: AsyncSession) -> None:
    service, _, user, code = await _issued(session)
    await service.verify(user, code, LOGIN)
    await session.commit()  # the caller commits, as AuthService does
    with pytest.raises(InvalidCodeError):
        await service.verify(user, code, LOGIN)


async def test_a_wrong_code_counts_an_attempt(session: AsyncSession) -> None:
    service, _, user, code = await _issued(session)
    with pytest.raises(InvalidCodeError):
        await service.verify(user, wrong_code(code), LOGIN)
    token: OneTimeToken | None = await _active(session, user)
    assert token is not None and token.attempts == 1


async def test_code_locks_after_max_attempts(session: AsyncSession) -> None:
    service, _, user, code = await _issued(session, max_attempts=3)
    for _ in range(3):
        with pytest.raises(InvalidCodeError):
            await service.verify(user, wrong_code(code), LOGIN)
    with pytest.raises(InvalidCodeError):  # even the correct code is refused now
        await service.verify(user, code, LOGIN)


async def test_an_expired_code_is_rejected(session: AsyncSession) -> None:
    service, _, user, code = await _issued(session, ttl=timedelta(seconds=-1))
    with pytest.raises(InvalidCodeError):
        await service.verify(user, code, LOGIN)


async def test_a_code_only_works_for_its_own_purpose(session: AsyncSession) -> None:
    service, _, user, code = await _issued(session, purpose=LOGIN)
    with pytest.raises(InvalidCodeError):
        await service.verify(user, code, TokenPurpose.PASSWORD_RESET)


async def test_a_new_code_replaces_the_old_one(session: AsyncSession) -> None:
    service, notifier, user, _ = await _issued(session)
    await service.issue(user, LOGIN)
    assert (
        await count_pending_tokens(session, user.uid) == 1
    )  # old one invalidated, not deleted
    await service.verify(user, notifier.last_code, LOGIN)  # the newest code works


async def test_lockout_invalidates_the_code(session: AsyncSession) -> None:
    service, _, user, code = await _issued(session, max_attempts=2)
    for _ in range(2):
        with pytest.raises(InvalidCodeError):
            await service.verify(user, wrong_code(code), LOGIN)
    assert (
        await _active(session, user) is None
    )  # dead: the user must request a new code
