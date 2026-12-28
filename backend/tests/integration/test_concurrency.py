from asyncio import gather
from collections.abc import Sequence
from contextlib import suppress
from uuid import UUID

import pytest
from app.core.enums import TokenPurpose
from app.core.exceptions.auth import CodeResendTooSoonError, InvalidCodeError
from app.models import OneTimeToken, User
from app.repositories.user import UserRepository
from app.services.verification import VerificationService
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.helpers import (
    RecordingNotifier,
    build_verification,
    count_pending_tokens,
    make_user,
    wrong_code,
)

LOGIN = TokenPurpose.LOGIN


# These tests use real commits via separate connections and the `engine` fixture, then clean up.
def _maker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def _committed_user(maker: async_sessionmaker[AsyncSession]) -> UUID:
    async with maker() as session:
        user: User = await make_user(session, verified=True)
        await session.commit()
        return user.uid


async def _delete_user(maker: async_sessionmaker[AsyncSession], uid: UUID) -> None:
    async with maker() as session:  # tokens go with it (ON DELETE CASCADE)
        await session.execute(delete(User).where(User.uid == uid))
        await session.commit()


async def _load_user(session: AsyncSession, uid: UUID) -> User:
    user: User | None = await UserRepository(session).get_by_id(uid)
    assert user is not None
    return user


async def _issue_code(
    maker: async_sessionmaker[AsyncSession], uid: UUID, max_attempts: int = 5
) -> str:
    notifier = RecordingNotifier()
    async with maker() as session:
        await build_verification(session, notifier, max_attempts=max_attempts).issue(
            await _load_user(session, uid), LOGIN
        )
    return notifier.last_code


async def test_set_initial_password_has_exactly_one_winner(engine: AsyncEngine) -> None:
    maker: async_sessionmaker[AsyncSession] = _maker(engine)
    uid: UUID = await _committed_user(maker)
    try:

        async def attempt(password_hash: str) -> bool:
            async with maker() as session:
                won: bool = await UserRepository(session).set_initial_password(
                    uid, password_hash
                )
                await session.commit()
                return won

        results: tuple[bool, bool, bool] = await gather(
            attempt("fake$a"), attempt("fake$b"), attempt("fake$c")
        )
        assert results.count(True) == 1
    finally:
        await _delete_user(maker, uid)


async def test_concurrent_verify_consumes_a_code_only_once(engine: AsyncEngine) -> None:
    maker: async_sessionmaker[AsyncSession] = _maker(engine)
    uid: UUID = await _committed_user(maker)
    try:
        code: str = await _issue_code(maker, uid)

        async def attempt() -> bool:
            async with maker() as session:
                service: VerificationService = build_verification(
                    session, RecordingNotifier()
                )
                try:
                    await service.verify(await _load_user(session, uid), code, LOGIN)
                    await session.commit()
                    return True
                except InvalidCodeError:
                    return False

        results: list[bool] = await gather(*(attempt() for _ in range(5)))
        assert results.count(True) == 1  # fails if get_active lacks FOR UPDATE
    finally:
        await _delete_user(maker, uid)


async def test_concurrent_wrong_guesses_cannot_exceed_the_attempt_limit(
    engine: AsyncEngine,
) -> None:
    maker: async_sessionmaker[AsyncSession] = _maker(engine)
    uid: UUID = await _committed_user(maker)
    try:
        code: str = await _issue_code(maker, uid, max_attempts=3)

        async def guess() -> None:
            async with maker() as session:
                service: VerificationService = build_verification(
                    session, RecordingNotifier(), max_attempts=3
                )
                with suppress(InvalidCodeError):
                    await service.verify(
                        await _load_user(session, uid), wrong_code(code), LOGIN
                    )

        await gather(*(guess() for _ in range(8)))

        async with maker() as session:
            tokens: Sequence[OneTimeToken] = (
                await session.scalars(
                    select(OneTimeToken).where(OneTimeToken.user_id == uid)
                )
            ).all()
            assert len(tokens) == 1
            assert tokens[0].attempts == 3  # no lost updates, no extra increments
            assert tokens[0].invalidated_at is not None  # the 3rd miss killed the code
            service: VerificationService = build_verification(
                session, RecordingNotifier(), max_attempts=3
            )
            with pytest.raises(InvalidCodeError):  # even the right code is refused
                await service.verify(await _load_user(session, uid), code, LOGIN)
    finally:
        await _delete_user(maker, uid)


async def test_concurrent_issue_leaves_exactly_one_active_code(
    engine: AsyncEngine,
) -> None:
    maker: async_sessionmaker[AsyncSession] = _maker(engine)
    uid: UUID = await _committed_user(maker)
    try:
        notifier = RecordingNotifier()

        async def attempt() -> None:
            async with maker() as session:
                service: VerificationService = build_verification(session, notifier)
                await service.issue(await _load_user(session, uid), LOGIN)

        results: list[BaseException | None] = await gather(
            *(attempt() for _ in range(4)), return_exceptions=True
        )
        assert all(r is None or isinstance(r, CodeResendTooSoonError) for r in results)

        async with maker() as session:
            assert await count_pending_tokens(session, uid) == 1
    finally:
        await _delete_user(maker, uid)
