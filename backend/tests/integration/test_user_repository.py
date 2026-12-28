from datetime import UTC, datetime, timedelta
from uuid import uuid7

import pytest
from app.core.exceptions.auth import UserAlreadyExistsError
from app.models import User
from app.repositories.user import UserRepository
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from tests.integration.helpers import make_user, unique_email


async def test_add_and_lookup(session: AsyncSession) -> None:
    repo = UserRepository(session)
    user = User(email=unique_email())
    await repo.add(user)
    assert await repo.get_by_email(user.email) is user
    assert await repo.get_by_id(user.uid) is user
    assert await repo.get_by_email(unique_email()) is None
    assert await repo.get_by_id(uuid7()) is None


async def test_duplicate_email_raises_domain_error_and_session_stays_usable(
    session: AsyncSession,
) -> None:
    first: User = await make_user(session)
    with pytest.raises(UserAlreadyExistsError):
        await UserRepository(session).add(User(email=first.email))
    # SAVEPOINT: no manual rollback needed, and earlier work in the session survives.
    assert await UserRepository(session).get_by_email(first.email) is first


async def test_check_violation_is_not_reported_as_duplicate(
    session: AsyncSession,
) -> None:
    with pytest.raises(IntegrityError):
        # a UserAlreadyExistsError here would fail the test
        await UserRepository(session).add(User(email="UPPER@example.com"))


async def test_set_initial_password_succeeds_only_once(session: AsyncSession) -> None:
    repo = UserRepository(session)
    user: User = await make_user(session, verified=True)
    assert await repo.set_initial_password(user.uid, "fake$one") is True
    assert await repo.set_initial_password(user.uid, "fake$two") is False
    await session.refresh(user)  # the conditional UPDATE bypasses the ORM object
    assert user.password_hash == "fake$one"


async def test_set_initial_password_needs_a_verified_email(
    session: AsyncSession,
) -> None:
    user: User = await make_user(session)  # unverified
    with pytest.raises(IntegrityError):
        await UserRepository(session).set_initial_password(user.uid, "fake$x")


async def test_delete_incomplete_removes_only_accounts_without_password(
    session: AsyncSession,
) -> None:
    repo = UserRepository(session)
    incomplete: User = await make_user(session, verified=True)
    complete: User = await make_user(session, password="pw")
    removed: int = await repo.delete_incomplete_before(
        datetime.now(UTC) + timedelta(days=1)
    )
    assert removed >= 1
    assert await repo.get_by_email(incomplete.email) is None
    assert await repo.get_by_email(complete.email) is not None


async def test_delete_incomplete_keeps_recent_accounts(session: AsyncSession) -> None:
    repo = UserRepository(session)
    recent: User = await make_user(session)
    await repo.delete_incomplete_before(datetime.now(UTC) - timedelta(days=1))
    assert await repo.get_by_email(recent.email) is not None


async def test_delete_removes_user(session: AsyncSession) -> None:
    repo = UserRepository(session)
    user: User = await make_user(session)
    await repo.delete(user)
    assert await repo.get_by_email(user.email) is None
