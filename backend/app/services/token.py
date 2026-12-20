import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from pydantic import SecretStr, ValidationError

from app.core.enums import TokenClaims, TokenType
from app.core.exceptions.auth import InvalidTokenError
from app.schemas import TokenPayload


@dataclass(frozen=True, slots=True)
class JWTSettings:
    key: SecretStr
    algorithm: str
    access_ttl: timedelta
    refresh_ttl: timedelta
    setup_ttl = timedelta(minutes=10)
    leeway = timedelta(seconds=10)


@dataclass(frozen=True, slots=True)
class IssuedToken:
    token: str
    payload: TokenPayload


class TokenService:
    def __init__(self, settings: JWTSettings) -> None:
        self._settings: JWTSettings = settings

    def create_access_token(self, user_id: uuid.UUID) -> IssuedToken:
        return self._encode(user_id, TokenType.ACCESS, self._settings.access_ttl)

    def create_refresh_token(self, user_id: uuid.UUID) -> IssuedToken:
        return self._encode(user_id, TokenType.REFRESH, self._settings.refresh_ttl)

    def create_setup_token(self, user_id: uuid.UUID) -> IssuedToken:
        return self._encode(user_id, TokenType.PASSWORD_SETUP, self._settings.setup_ttl)

    def decode_token(self, token: str, expected_type: TokenType) -> TokenPayload:
        try:
            claims = jwt.decode(
                jwt=token,
                key=self._settings.key.get_secret_value(),
                algorithms=[self._settings.algorithm],
                options={
                    "require": [
                        TokenClaims.JWT_ID,
                        TokenClaims.SUBJECT,
                        TokenClaims.TYPE,
                        TokenClaims.ISSUED_AT,
                        TokenClaims.EXPIRY,
                    ]
                },
                leeway=self._settings.leeway,
            )
            payload: TokenPayload = TokenPayload.model_validate(claims)
        except (jwt.InvalidTokenError, ValidationError) as exc:
            raise InvalidTokenError() from exc

        if payload.token_type is not expected_type:
            raise InvalidTokenError()
        return payload

    def _encode(
        self, user_id: uuid.UUID, token_type: TokenType, expires_delta: timedelta
    ) -> IssuedToken:
        now: datetime = datetime.now(UTC).replace(microsecond=0)
        payload = TokenPayload(
            jwt_id=uuid.uuid7(),
            user_id=user_id,
            token_type=token_type,
            issued_at=now,
            expires_at=now + expires_delta,
        )
        token: str = jwt.encode(
            payload=payload.model_dump(mode="json", by_alias=True),
            key=self._settings.key.get_secret_value(),
            algorithm=self._settings.algorithm,
        )
        return IssuedToken(token=token, payload=payload)
