from typing import Self
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.auth import NewPassword
from app.schemas.base import BaseResponse, BaseSchema
from app.schemas.types import (
    DOB,
    Email,
    LoginEmail,
    LoginPassword,
    Name,
)


# -- Request --
class ProfileCreate(BaseSchema):
    name: Name
    dob: DOB


class ProfileUpdate(BaseSchema):
    name: Name | None = None
    dob: DOB | None = None

    @model_validator(mode="after")
    def validate_update_payload(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("At least one profile field must be provided.")
        return self


class EmailChange(BaseSchema):
    new_email: Email
    current_password: LoginPassword


class PasswordChange(NewPassword):
    current_password: LoginPassword

    @model_validator(mode="after")
    def _must_differ(self) -> Self:
        if self.new_password == self.current_password:
            raise ValueError("New password must differ from the current one.")
        return self


# -- Response --
class UserResponse(BaseResponse):
    user_id: UUID = Field(validation_alias="uid")
    email: LoginEmail
    name: Name | None = None
    dob: DOB | None = None
    is_active: bool
    is_verified: bool
