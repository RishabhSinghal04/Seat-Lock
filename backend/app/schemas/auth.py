from app.schemas.base import BaseSchema
from app.schemas.types import (
    Email,
    LoginEmail,
    LoginPassword,
    StrongPassword,
    VerificationCode,
)


# -- Requests --
class UserSignup(BaseSchema):
    email: Email
    password: StrongPassword


class UserLogin(BaseSchema):
    email: LoginEmail
    password: LoginPassword


class PasswordForgot(BaseSchema):
    email: LoginEmail


class PasswordReset(BaseSchema):
    new_password: StrongPassword


class CodeConfirm(BaseSchema):
    email: LoginEmail
    code: VerificationCode


class RefreshRequest(BaseSchema):
    refresh_token: str
