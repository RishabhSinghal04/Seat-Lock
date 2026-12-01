from app.core.exceptions.base import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
)


class InvalidTokenError(AuthenticationError):
    default_message = "The token is invalid or expired."


class UserNotVerifiedError(AuthorizationError):
    default_message = "Please verify your account before logging in."


class UserAlreadyExistsError(ConflictError):
    default_message = "A user with these details already exists."
