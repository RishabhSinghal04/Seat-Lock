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


class CodeConfirm(BaseSchema):
    email: LoginEmail
    code: VerificationCode


class SetPassword(BaseSchema):
    password_token: str
    password: StrongPassword


class UserLogin(BaseSchema):
    email: LoginEmail
    password: LoginPassword


class PasswordForgot(BaseSchema):
    email: LoginEmail


class PasswordReset(CodeConfirm):
    new_password: StrongPassword


class RefreshRequest(BaseSchema):
    refresh_token: str
