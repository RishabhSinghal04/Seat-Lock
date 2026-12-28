from datetime import datetime
from hmac import compare_digest
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.enums import TokenPurpose
from app.core.exceptions.auth import CodeResendTooSoonError
from app.models import OneTimeToken, RefreshToken
from app.repositories.base import PG_UNIQUE_VIOLATION, BaseRepository, get_sqlstate


class OneTimeTokenRepository(BaseRepository):
    async def add(self, token: OneTimeToken) -> None:
        try:
            async with self.session.begin_nested():
                self.session.add(token)
        except IntegrityError as exc:
            if get_sqlstate(exc) == PG_UNIQUE_VIOLATION:
                raise CodeResendTooSoonError() from exc
            raise

    async def get_active(
        self, user_id: UUID, purpose: TokenPurpose, now: datetime
    ) -> OneTimeToken | None:
        return await self.session.scalar(
            select(OneTimeToken)
            .where(
                OneTimeToken.user_id == user_id,
                OneTimeToken.purpose == purpose,
                OneTimeToken.consumed_at.is_(None),
                OneTimeToken.invalidated_at.is_(None),
                OneTimeToken.expires_at > now,
            )
            .order_by(OneTimeToken.created_at.desc())
            .limit(1)
            .with_for_update()
        )

    # async def invalidate_active(
    #     self, user_id: UUID, purpose: TokenPurpose, now: datetime
    # ) -> None:
    #     await self.session.execute(
    #         update(OneTimeToken)
    #         .where(
    #             OneTimeToken.user_id == user_id,
    #             OneTimeToken.purpose == purpose,
    #             OneTimeToken.consumed_at.is_(None),
    #         )
    #         .values(invalidated_at=now)
    #     )

    async def invalidate_pending(
        self, user_id: UUID, purpose: TokenPurpose, now: datetime
    ) -> None:
        await self.session.execute(
            update(OneTimeToken)
            .where(
                OneTimeToken.user_id == user_id,
                OneTimeToken.purpose == purpose,
                OneTimeToken.consumed_at.is_(None),
                OneTimeToken.invalidated_at.is_(None),
            )
            .values(invalidated_at=now)
        )

    async def latest_created_at(
        self, user_id: UUID, purpose: TokenPurpose
    ) -> datetime | None:
        return await self.session.scalar(
            select(func.max(OneTimeToken.created_at)).where(
                OneTimeToken.user_id == user_id, OneTimeToken.purpose == purpose
            )
        )

    def matches(self, token: OneTimeToken, candidate_hash: str) -> bool:
        return compare_digest(token.token_hash, candidate_hash)


class RefreshTokenRepository(BaseRepository):
    async def add(self, token: RefreshToken) -> None:
        self.session.add(token)
        await self.session.flush()

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        return await self.session.scalar(
            select(RefreshToken)
            .where(RefreshToken.token_hash == token_hash)
            .with_for_update()
        )

    async def revoke_family(self, family_id: UUID, now: datetime) -> None:
        await self.session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None)
            )
            .values(revoked_at=now)
        )

    async def revoke_all_for_user(self, user_id: UUID, now: datetime) -> None:
        await self.session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
