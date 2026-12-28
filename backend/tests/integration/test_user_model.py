from uuid import UUID

import pytest
from app.models import User
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from tests.integration.helpers import make_user, unique_email


async def test_email_is_unique(session: AsyncSession) -> None:
    email: str = unique_email()
    await make_user(session, email=email)
    with pytest.raises(IntegrityError):
        await make_user(session, email=email)


async def test_email_must_be_lowercase(session: AsyncSession) -> None:
    with pytest.raises(IntegrityError):
        await make_user(session, email="Mixed.Case@Example.com")


async def test_password_requires_verified_email(session: AsyncSession) -> None:
    session.add(User(email=unique_email(), password_hash="fake$x"))
    with pytest.raises(IntegrityError):
        await session.flush()


async def test_defaults_are_applied(session: AsyncSession) -> None:
    user: User = await make_user(session)
    await session.refresh(user)  # load server-side defaults (no lazy IO in async)
    assert user.uid is not None and user.is_active is True
    assert user.password_hash is None and user.is_verified is False
    # cooldown arithmetic needs tz-aware times
    assert user.created_at.tzinfo is not None


async def test_is_verified_works_inside_sql(session: AsyncSession) -> None:
    verified: User = await make_user(session, verified=True)
    unverified: User = await make_user(session)
    found: set[UUID] = set(
        await session.scalars(
            select(User.uid).where(
                User.is_verified, User.uid.in_([verified.uid, unverified.uid])
            )
        )
    )
    assert found == {verified.uid}
