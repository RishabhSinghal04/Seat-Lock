from datetime import UTC, datetime
from uuid import UUID, uuid7

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import TokenType
from app.core.exceptions.auth import InvalidTokenError
from app.core.logging_config import get_logger
from app.core.security import TokenHasher, is_token_stale
from app.models import RefreshToken, User
from app.repositories.token import RefreshTokenRepository
from app.repositories.user import UserRepository
from app.schemas import TokenPayload, TokenResponse
from app.services.token import IssuedToken, TokenService

logger = get_logger(__name__)


class SessionService:
    def __init__(
        self,
        session: AsyncSession,
        refresh_tokens: RefreshTokenRepository,
        users: UserRepository,
        tokens: TokenService,
        hasher: TokenHasher,
    ) -> None:
        self._session: AsyncSession = session
        self._refresh_tokens: RefreshTokenRepository = refresh_tokens
        self._users: UserRepository = users
        self._tokens: TokenService = tokens
        self._hasher: TokenHasher = hasher

    async def start(self, user: User) -> TokenResponse:
        pair, _ = await self._issue(user.uid, uuid7())
        return pair

    async def refresh(self, raw_token: str) -> TokenResponse:
        payload: TokenPayload = self._tokens.decode_token(raw_token, TokenType.REFRESH)
        now: datetime = datetime.now(UTC)
        stored: RefreshToken | None = await self._refresh_tokens.get_by_hash(
            self._hasher.hash(raw_token)
        )
        if stored is None:
            raise InvalidTokenError()
        if stored.revoked_at is not None:
            await self._refresh_tokens.revoke_family(stored.family_id, now)
            await self._session.commit()
            logger.warning("refresh token reuse", user_id=stored.user_id)
            raise InvalidTokenError()

        user: User | None = await self._users.get_by_id(payload.user_id)
        if (
            user is None
            or not user.is_active
            or is_token_stale(payload.issued_at, user.password_changed_at)
        ):
            raise InvalidTokenError()
        pair, new_row = await self._issue(user.uid, stored.family_id)
        stored.revoked_at = now
        stored.replaced_by_id = new_row.uid
        await self._session.commit()
        return pair

    async def logout(self, raw_token: str) -> None:
        stored: RefreshToken | None = await self._refresh_tokens.get_by_hash(
            self._hasher.hash(raw_token)
        )
        if stored is not None:
            await self._refresh_tokens.revoke_family(
                stored.family_id, datetime.now(UTC)
            )
            await self._session.commit()
            logger.info("logout", user_id=stored.user_id)

    async def revoke_all(self, user_id: UUID) -> None:
        await self._refresh_tokens.revoke_all_for_user(user_id, datetime.now(UTC))

    async def _issue(
        self, user_id: UUID, family_id: UUID
    ) -> tuple[TokenResponse, RefreshToken]:
        access_token: IssuedToken = self._tokens.create_access_token(user_id)
        refresh_token: IssuedToken = self._tokens.create_refresh_token(user_id)
        row = RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=self._hasher.hash(refresh_token.token),
            expires_at=refresh_token.payload.expires_at,
        )
        await self._refresh_tokens.add(row)
        return TokenResponse(
            access_token=access_token.token, refresh_token=refresh_token.token
        ), row
