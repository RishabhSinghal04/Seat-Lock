from datetime import datetime, timedelta

import pytest
from app.core.enums import TokenPurpose
from app.core.exceptions.auth import (
    AccountInactiveError,
    InvalidCodeError,
    InvalidCredentialsError,
    PasswordAlreadySetError,
)
from app.core.exceptions.email import EmailDeliveryError
from app.models import User
from app.repositories.user import UserRepository
from app.schemas.base import MessageResponse
from app.schemas.token import SetupTokenResponse
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession
from tests.integration.helpers import (
    PASSWORD,
    build_auth,
    data,
    make_user,
    unique_email,
    wrong_code,
)

NEW_PASSWORD = "N3w!Passw0rd#"


async def test_signup_creates_an_unverified_user_without_password(
    session: AsyncSession,
) -> None:
    service, notifier = build_auth(session)
    email: str = unique_email()
    await service.signup(data(email=email))
    user: User | None = await UserRepository(session).get_by_email(email)
    assert user is not None and user.password_hash is None and not user.is_verified
    assert [(s.to, s.purpose) for s in notifier.sent] == [
        (email, TokenPurpose.EMAIL_VERIFICATION)
    ]


async def test_signup_answers_identically_for_every_account_state(
    session: AsyncSession,
) -> None:
    service, _ = build_auth(session)
    emails: list[str] = [
        unique_email(),  # new
        (await make_user(session)).email,  # unverified
        (await make_user(session, verified=True)).email,  # verified, no password
        (await make_user(session, password=PASSWORD)).email,  # complete
        (await make_user(session, verified=True, active=False)).email,  # banned
    ]
    responses: list[MessageResponse] = [
        await service.signup(data(email=e)) for e in emails
    ]
    assert all(r == responses[0] for r in responses)


async def test_signup_sends_nothing_for_complete_or_banned_accounts(
    session: AsyncSession,
) -> None:
    service, notifier = build_auth(session)
    complete: User = await make_user(session, password=PASSWORD)
    banned: User = await make_user(session, verified=True, active=False)
    await service.signup(data(email=complete.email))
    await service.signup(data(email=banned.email))
    assert notifier.sent == []


async def test_signup_hides_the_resend_cooldown(session: AsyncSession) -> None:
    service, notifier = build_auth(session, cooldown=timedelta(seconds=60))
    email: str = unique_email()
    first: MessageResponse = await service.signup(data(email=email))
    second: MessageResponse = await service.signup(data(email=email))
    # throttled: must not raise or differ
    assert first == second and len(notifier.sent) == 1


async def test_abandoned_setup_can_be_resumed(session: AsyncSession) -> None:
    # The edge case: email verified, password never set.
    service, notifier = build_auth(session)
    user: User = await make_user(session, verified=True)
    verified_at: datetime | None = user.email_verified_at
    await service.signup(data(email=user.email))  # sends a fresh code
    result: SetupTokenResponse = await service.verify_email(
        data(email=user.email, code=notifier.last_code)
    )
    assert result.setup_token == f"setup:{user.uid}"
    assert user.email_verified_at == verified_at  # original timestamp kept


async def test_user_without_password_can_recover_through_forgot_password(
    session: AsyncSession,
) -> None:
    service, notifier = build_auth(session)
    user: User = await make_user(session, verified=True)
    await service.forgot_password(data(email=user.email))
    await service.reset_password(
        data(
            email=user.email, code=notifier.last_code, new_password=SecretStr(PASSWORD)
        )
    )
    await service.login(data(email=user.email, password=SecretStr(PASSWORD)))


async def test_full_flow_from_signup_to_tokens(session: AsyncSession) -> None:
    service, notifier = build_auth(session)
    email: str = unique_email()
    await service.signup(data(email=email))
    setup: SetupTokenResponse = await service.verify_email(
        data(email=email, code=notifier.last_code)
    )
    user: User | None = await UserRepository(session).get_by_email(email)
    assert user is not None and user.is_verified
    assert setup.setup_token == f"setup:{user.uid}"

    await service.set_password(data(new_password=SecretStr(PASSWORD)), user)
    await session.refresh(user)  # the conditional UPDATE bypasses the ORM object

    await service.login(data(email=email, password=SecretStr(PASSWORD)))
    assert notifier.sent[-1].purpose == TokenPurpose.LOGIN
    tokens = await service.verify_login_code(data(email=email, code=notifier.last_code))
    assert tokens.access_token == f"access:{user.uid}"
    assert tokens.refresh_token == f"refresh:{user.uid}"


async def test_set_password_cannot_be_repeated(session: AsyncSession) -> None:
    service, _ = build_auth(session)
    user: User = await make_user(session, verified=True)
    await service.set_password(data(new_password=SecretStr(PASSWORD)), user)
    with pytest.raises(PasswordAlreadySetError):
        await service.set_password(data(password=SecretStr("Another!Passw0rd1")), user)


async def test_login_failures_are_indistinguishable(session: AsyncSession) -> None:
    service, notifier = build_auth(session)
    complete: User = await make_user(session, password=PASSWORD)
    no_password: User = await make_user(session, verified=True)
    attempts = [
        data(email=complete.email, password=SecretStr("wrong")),  # wrong password
        data(email=unique_email(), password=SecretStr(PASSWORD)),  # unknown email
        data(email=no_password.email, password=SecretStr(PASSWORD)),  # no password yet
    ]
    for attempt in attempts:
        with pytest.raises(InvalidCredentialsError):
            await service.login(attempt)
    assert notifier.sent == []


async def test_banned_user_is_refused_after_the_correct_password(
    session: AsyncSession,
) -> None:
    service, _ = build_auth(session)
    user: User = await make_user(session, password=PASSWORD, active=False)
    with pytest.raises(AccountInactiveError):
        await service.login(data(email=user.email, password=SecretStr(PASSWORD)))


async def test_verify_email_does_not_reveal_account_state(
    session: AsyncSession,
) -> None:
    service, notifier = build_auth(session)
    banned: User = await make_user(session, verified=True, active=False)
    complete: User = await make_user(session, password=PASSWORD)
    for email in (unique_email(), banned.email, complete.email):
        with pytest.raises(InvalidCodeError):
            await service.verify_email(data(email=email, code="123456"))
    pending: User = await make_user(session)
    await service.signup(data(email=pending.email))
    with pytest.raises(InvalidCodeError):  # real account, wrong code
        await service.verify_email(
            data(email=pending.email, code=wrong_code(notifier.last_code))
        )


async def test_forgot_and_reset_password(session: AsyncSession) -> None:
    service, notifier = build_auth(session)
    user: User = await make_user(session, password=PASSWORD)
    await service.forgot_password(data(email=user.email))
    await service.reset_password(
        data(
            email=user.email,
            code=notifier.last_code,
            new_password=SecretStr(NEW_PASSWORD),
        )
    )
    assert user.password_changed_at is not None
    with pytest.raises(InvalidCredentialsError):
        await service.login(data(email=user.email, password=SecretStr(PASSWORD)))
    await service.login(data(email=user.email, password=SecretStr(NEW_PASSWORD)))


async def test_forgot_password_answers_identically_and_hides_send_failures(
    session: AsyncSession,
) -> None:
    service, notifier = build_auth(session)
    known: MessageResponse = await service.forgot_password(
        data(email=(await make_user(session, password=PASSWORD)).email)
    )
    unknown: MessageResponse = await service.forgot_password(data(email=unique_email()))
    assert known == unknown and len(notifier.sent) == 1
    notifier.fail_with = EmailDeliveryError()  # SMTP down: same answer, no 503
    other: User = await make_user(session, password=PASSWORD)
    assert await service.forgot_password(data(email=other.email)) == known
