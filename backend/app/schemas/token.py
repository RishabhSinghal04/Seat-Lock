import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, ConfigDict, Field, field_serializer

from app.core.enums import TokenClaims, TokenType
from app.schemas.base import BaseResponse, BaseSchema, MessageResponse


class TokenPayload(BaseSchema):
    model_config = ConfigDict(validate_by_name=True)

    jwt_id: uuid.UUID = Field(alias=TokenClaims.JWT_ID)
    user_id: uuid.UUID = Field(alias=TokenClaims.SUBJECT)
    token_type: TokenType = Field(alias=TokenClaims.TYPE)
    issued_at: AwareDatetime = Field(alias=TokenClaims.ISSUED_AT)
    expires_at: AwareDatetime = Field(alias=TokenClaims.EXPIRY)

    @field_serializer("issued_at", "expires_at", return_type=int)
    def _serialize_numeric_date(self, value: datetime) -> int:
        return int(value.timestamp())


class TokenResponse(BaseResponse):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"


class SetupTokenResponse(MessageResponse):
    setup_token: str | None = None
