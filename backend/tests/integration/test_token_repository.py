from datetime import UTC, datetime, timedelta
from uuid import uuid7

import pytest
from app.core.enums import TokenPurpose
from app.core.exceptions.auth import CodeResendTooSoonError
from app.models import OneTimeToken, User
from app.repositories.token import OneTimeTokenRepository
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from tests.integration.helpers import TEST_HASHER, make_user

LOGIN = TokenPurpose.LOGIN


async def make_token(
    session: AsyncSession,
    user: User,
    purpose: TokenPurpose = LOGIN,
    *,
    code: str | None = None,
    expires_in: timedelta = timedelta(minutes=10),
    consumed: bool = False,
    invalidated: bool = False,
) -> OneTimeToken:
    now: datetime = datetime.now(UTC)
    token = OneTimeToken(
        user_id=user.uid,
        purpose=purpose,
        token_hash=TEST_HASHER.hash(code or uuid7().hex),
        expires_at=now + expires_in,
        consumed_at=now if consumed else None,
        invalidated_at=now if invalidated else None,
    )
    await OneTimeTokenRepository(session).add(token)
    return token


async def test_get_active_returns_a_live_token(session: AsyncSession) -> None:
    user: User = await make_user(session)
    token: OneTimeToken = await make_token(session, user)
    found: OneTimeToken | None = await OneTimeTokenRepository(session).get_active(
        user.uid, LOGIN, datetime.now(UTC)
    )
    assert found is token


@pytest.mark.parametrize(
    "consumed, invalidated, expires_in",
    [
        pytest.param(True, True, timedelta(seconds=10)),
        pytest.param(True, True, timedelta(seconds=-1)),
        pytest.param(False, False, timedelta(seconds=-1)),
    ],
    ids=["consumed", "invalidated", "expired"],
)
async def test_get_active_ignores_dead_tokens(
    session: AsyncSession, consumed: bool, invalidated: bool, expires_in: timedelta
) -> None:
    user: User = await make_user(session)
    await make_token(
        session, user, expires_in=expires_in, consumed=consumed, invalidated=invalidated
    )
    found: OneTimeToken | None = await OneTimeTokenRepository(session).get_active(
        user.uid, LOGIN, datetime.now(UTC)
    )
    assert found is None


async def test_get_active_is_scoped_to_user_and_purpose(session: AsyncSession) -> None:
    owner, other = await make_user(session), await make_user(session)
    await make_token(session, owner, LOGIN)
    repo, now = OneTimeTokenRepository(session), datetime.now(UTC)
    assert await repo.get_active(other.uid, LOGIN, now) is None
    assert await repo.get_active(owner.uid, TokenPurpose.PASSWORD_RESET, now) is None


async def test_invalidate_pending_marks_only_matching_pending_tokens(
    session: AsyncSession,
) -> None:
    user: User = await make_user(session)
    done: OneTimeToken = await make_token(session, user, LOGIN, consumed=True)
    login: OneTimeToken = await make_token(session, user, LOGIN)
    reset: OneTimeToken = await make_token(session, user, TokenPurpose.PASSWORD_RESET)
    await OneTimeTokenRepository(session).invalidate_pending(
        user.uid, LOGIN, datetime.now(UTC)
    )
    for token in (done, login, reset):
        await session.refresh(token)
    assert login.invalidated_at is not None and login.consumed_at is None
    assert done.invalidated_at is None  # consumed tokens are left alone
    assert reset.invalidated_at is None  # other purposes are left alone


async def test_only_one_active_token_per_user_and_purpose(
    session: AsyncSession,
) -> None:
    user: User = await make_user(session)
    await make_token(session, user)
    with pytest.raises(CodeResendTooSoonError):  # partial unique index
        await make_token(session, user)


async def test_latest_created_at(session: AsyncSession) -> None:
    user: User = await make_user(session)
    repo = OneTimeTokenRepository(session)
    assert await repo.latest_created_at(user.uid, LOGIN) is None
    await make_token(session, user)
    latest: datetime | None = await repo.latest_created_at(user.uid, LOGIN)
    # tz-aware, or cooldown math breaks
    assert latest is not None and latest.tzinfo is not None


async def test_deleting_user_cascades_to_tokens(session: AsyncSession) -> None:
    user: User = await make_user(session)
    await make_token(session, user)
    await session.delete(user)
    await session.flush()
    remaining: int | None = await session.scalar(
        select(func.count())
        .select_from(OneTimeToken)
        .where(OneTimeToken.user_id == user.uid)
    )
    assert remaining == 0


async def test_invalidate_pending_keeps_the_original_timestamp(
    session: AsyncSession,
) -> None:
    user: User = await make_user(session)
    token: OneTimeToken = await make_token(session, user, invalidated=True)
    original: datetime | None = token.invalidated_at
    await OneTimeTokenRepository(session).invalidate_pending(
        user.uid, LOGIN, datetime.now(UTC) + timedelta(hours=1)
    )
    await session.refresh(token)
    # fails if issue() used invalidate_active's logic
    assert token.invalidated_at == original


async def test_dead_tokens_do_not_block_a_new_one(session: AsyncSession) -> None:
    user: User = await make_user(session)
    await make_token(session, user, consumed=True)
    await make_token(session, user, invalidated=True)
    # must not raise: the index covers only pending rows
    await make_token(session, user)
