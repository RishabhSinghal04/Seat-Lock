from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import TokenPurpose
from app.core.exceptions.auth import (
    AccountInactiveError,
    CodeResendTooSoonError,
    InvalidCodeError,
    InvalidCredentialsError,
    PasswordAlreadySetError,
    UserAlreadyExistsError,
)
from app.core.exceptions.email import EmailDeliveryError
from app.core.logging_config import get_logger
from app.core.security import PasswordService
from app.models import User
from app.repositories.user import UserRepository
from app.schemas import (
    CodeConfirm,
    MessageResponse,
    NewPassword,
    PasswordForgot,
    PasswordReset,
    SetupTokenResponse,
    TokenResponse,
    UserLogin,
    UserSignup,
)
from app.services.session import SessionService
from app.services.token import TokenService
from app.services.verification import VerificationService

logger = get_logger(__name__)

_SIGNUP_SENT: str = "A verification code may be sent to your email. If you already have an account, sign in instead."
_LOGIN_SENT: str = (
    "Your sign-in code has been sent to the email address associated with your account."
)
_RESET_SENT: str = (
    "If an account exists with this email address, a password reset code has been sent."
)


class AuthService:
    def __init__(
        self,
        session: AsyncSession,
        users: UserRepository,
        verification: VerificationService,
        tokens: TokenService,
        session_service: SessionService,
        password_service: PasswordService,
    ) -> None:
        self._session: AsyncSession = session
        self._users: UserRepository = users
        self._verification: VerificationService = verification
        self._tokens: TokenService = tokens
        self._session_service: SessionService = session_service
        self._password_service: PasswordService = password_service

    # -- Signup --
    async def signup(self, credentials: UserSignup) -> MessageResponse:
        """
        Outcome per account state (the response is identical in every case).
        no account: create + send code
        active, no password (unverified, or verified but never set a password): send code (recovers abandoned setup)
        active, password set: nothing
        inactive (banned): nothing
        unverified + password is impossible: CHECK password_requires_verified_email
        """
        existing_user: User | None = await self._users.get_by_email(credentials.email)
        if existing_user is None:
            user: User | None = await self._create_user(credentials.email)
        elif existing_user.is_active and existing_user.password_hash is None:
            user = existing_user
        else:
            user = None
        if user is not None:
            await self._issue_quietly(user, TokenPurpose.EMAIL_VERIFICATION)
        return MessageResponse(message=_SIGNUP_SENT)

    async def _create_user(self, email: str) -> User | None:
        user = User(email=email)
        try:
            await self._users.add(user)
        except UserAlreadyExistsError:
            logger.debug("signup race lost")
            return None
        await self._session.commit()
        logger.info("user created", user_id=user.uid)
        return user

    async def _issue_quietly(self, user: User, purpose: TokenPurpose) -> None:
        try:
            await self._verification.issue(user, purpose)
        except CodeResendTooSoonError:
            logger.info("code throttled", user_id=user.uid)
        except EmailDeliveryError:
            logger.warning(
                "code email failed", user_id=user.uid, purpose=purpose, exc_info=True
            )

    # -- Login --
    async def login(self, credentials: UserLogin) -> MessageResponse:
        user: User | None = await self._users.get_by_email(credentials.email)
        stored_hash: str | None = user.password_hash if user else None
        is_password_valid: bool = await self._password_service.verify(
            hashed=stored_hash or self._password_service.dummy_hash,
            password=credentials.password,
        )
        if user is None or stored_hash is None or not is_password_valid:
            logger.info("login failed", user_id=user.uid if user else None)
            raise InvalidCredentialsError()
        self._ensure_active(user)
        await self._verification.issue(user, TokenPurpose.LOGIN)
        return MessageResponse(message=_LOGIN_SENT)

    def _ensure_active(self, user: User) -> None:
        if not user.is_active:
            raise AccountInactiveError()

    # -- Verification --
    async def _get_active_user(self, email: str) -> User:
        user: User | None = await self._users.get_by_email(email)
        if user is None or not user.is_active:
            logger.info(
                "code rejected",
                reason="no active user",
                user_id=user.uid if user else None,
            )
            raise InvalidCodeError()
        return user

    async def verify_email(self, data: CodeConfirm) -> SetupTokenResponse:
        user: User = await self._get_active_user(data.email)
        if user.password_hash is not None:
            raise InvalidCodeError()
        await self._verification.verify(
            user, data.code, TokenPurpose.EMAIL_VERIFICATION
        )
        if not user.is_verified:
            user.email_verified_at = datetime.now(UTC)
        setup_token: str = self._tokens.create_setup_token(user.uid).token
        await self._session.commit()
        logger.info("email verified", user_id=user.uid)
        return SetupTokenResponse(
            message="Email verified. Set a password to finish signing up",
            setup_token=setup_token,
        )

    async def verify_login_code(self, data: CodeConfirm) -> TokenResponse:
        user: User = await self._get_active_user(data.email)
        if user.password_hash is None:
            raise InvalidCodeError()
        await self._verification.verify(user, data.code, TokenPurpose.LOGIN)
        access_token: str = self._tokens.create_access_token(user.uid).token
        refresh_token: str = self._tokens.create_refresh_token(user.uid).token
        await self._session_service.start(user)
        await self._session.commit()
        logger.info("login successful", user_id=user.uid)
        return TokenResponse(access_token=access_token, refresh_token=refresh_token)

    # -- Password --
    async def set_password(self, data: NewPassword, user: User) -> MessageResponse:
        self._ensure_active(user)
        if user.password_hash is not None:
            raise PasswordAlreadySetError()
        password_hash: str = await self._password_service.hash(data.new_password)
        if not await self._users.set_initial_password(user.uid, password_hash):
            raise PasswordAlreadySetError()
        await self._session.commit()
        logger.info("password set", user_id=user.uid)
        return MessageResponse(message="Password set. You can now sign in.")

    async def forgot_password(self, data: PasswordForgot) -> MessageResponse:
        user: User | None = await self._users.get_by_email(data.email)
        if user and user.is_active and user.is_verified:
            await self._issue_quietly(user, TokenPurpose.PASSWORD_RESET)
        return MessageResponse(message=_RESET_SENT)

    async def reset_password(self, data: PasswordReset) -> MessageResponse:
        user: User = await self._get_active_user(data.email)
        if not user.is_verified:
            raise InvalidCodeError()
        await self._verification.verify(user, data.code, TokenPurpose.PASSWORD_RESET)
        user.password_hash = await self._password_service.hash(data.new_password)
        user.password_changed_at = datetime.now(UTC).replace(microsecond=0)
        await self._session_service.revoke_all(user.uid)
        await self._session.commit()
        logger.info("password reset successful", user_id=user.uid)
        return MessageResponse(message="Your password has been reset successfully.")
