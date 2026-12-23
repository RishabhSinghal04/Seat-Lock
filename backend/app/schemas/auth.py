from typing import Self

from pydantic import SecretStr, model_validator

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


class UserLogin(BaseSchema):
    email: LoginEmail
    password: LoginPassword


class NewPassword(BaseSchema):
    new_password: StrongPassword
    confirm_password: SecretStr

    @model_validator(mode="after")
    def _must_match(self) -> Self:
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


class PasswordForgot(BaseSchema):
    email: LoginEmail


class PasswordReset(CodeConfirm, NewPassword):
    """Code + new password + confirmation (all fields come from the two bases)."""


class RefreshRequest(BaseSchema):
    refresh_token: str
