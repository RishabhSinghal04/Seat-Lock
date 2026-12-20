from app.core.exceptions.base import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    TooManyRequestsError,
)


class InvalidTokenError(AuthenticationError):
    default_message = "The token is invalid or expired."


class UserNotVerifiedError(AuthorizationError):
    default_message = "Please verify your account before logging in."


class UserAlreadyVerifiedError(AuthorizationError):
    default_message = "Your account is already verified."


class UserAlreadyExistsError(ConflictError):
    default_message = "A user with these details already exists."


class AccountInactiveError(AuthorizationError):
    default_message = "Your account is currently inactive."


class InvalidCredentialsError(AuthenticationError):
    default_message = "Email or password is incorrect."


class InvalidCodeError(AuthenticationError):
    default_message = "Invalid or expired verification code"


class CodeResendTooSoonError(TooManyRequestsError):
    default_message = (
        "A code was sent recently. Please wait a moment before requesting another."
    )


class PasswordAlreadySetError(ConflictError):
    default_message = "A password has already been set for this account."
