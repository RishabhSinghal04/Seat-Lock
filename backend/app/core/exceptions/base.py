from http import HTTPStatus
from typing import ClassVar, override

type JSONValue = (
    str | int | float | bool | None | list[JSONValue] | dict[str, JSONValue]
)


class AppError(Exception):
    status_code: ClassVar[HTTPStatus] = HTTPStatus.INTERNAL_SERVER_ERROR
    default_message: ClassVar[str] = "an unexpected error occurred"

    def __init__(
        self, message: str | None = None, extra: dict[str, JSONValue] | None = None
    ) -> None:
        self.message: str = message if message is not None else self.default_message
        self.extra: dict[str, JSONValue] = extra if extra is not None else {}
        super().__init__(self.message)

    @override
    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}("
            f"status_code={self.status_code.value}, "
            f"message={self.message!r}, "
            f"extra={self.extra!r})"
        )


# HTTP 400
class BadRequestError(AppError):
    status_code = HTTPStatus.BAD_REQUEST
    default_message = "The request could not be processed due to invalid input."


# HTTP 401
class AuthenticationError(AppError):
    status_code = HTTPStatus.UNAUTHORIZED
    default_message = "Authentication failed. Credentials are missing or invalid."


# HTTP 403
class AuthorizationError(AppError):
    status_code = HTTPStatus.FORBIDDEN
    default_message = "You do not have permission to access this resource."


# HTTP 404
class NotFoundError(AppError):
    status_code = HTTPStatus.NOT_FOUND
    default_message = "The requested resource was not found"


# HTTP 405
class MethodNotAllowedError(AppError):
    status_code = HTTPStatus.METHOD_NOT_ALLOWED
    default_message = "This HTTP method is not allowed for the requested resource."


# HTTP 408
class RequestTimeoutError(AppError):
    status_code = HTTPStatus.REQUEST_TIMEOUT
    default_message = "The request timed out. Please try again."


# HTTP 409
class ConflictError(AppError):
    status_code = HTTPStatus.CONFLICT
    default_message = "The request conflicts with the current state of the resource."


# HTTP 422
class UnprocessableEntityError(AppError):
    status_code = HTTPStatus.UNPROCESSABLE_ENTITY
    default_message = "The request contains valid syntax but cannot be processed."


# HTTP 429
class TooManyRequestsError(AppError):
    status_code = HTTPStatus.TOO_MANY_REQUESTS
    default_message = "Too many requests. Please try again later."
