from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.engine.result import ScalarResult
from sqlalchemy.exc import IntegrityError

from app.core.exceptions.auth import UserAlreadyExistsError
from app.core.exceptions.user import ResourceInUseError
from app.models import User
from app.repositories.base import (
    PG_FOREIGN_KEY_VIOLATION,
    PG_RESTRICT_VIOLATION,
    PG_UNIQUE_VIOLATION,
    BaseRepository,
    get_sqlstate,
)


class UserRepository(BaseRepository):
    async def get_by_email(self, email: str) -> User | None:
        return await self.session.scalar(select(User).where(User.email == email))

    async def get_by_id(self, user_id: UUID) -> User | None:
        return await self.session.get(User, user_id)

    async def add(self, user: User) -> None:
        try:
            async with self.session.begin_nested():
                self.session.add(user)
        except IntegrityError as exc:
            if get_sqlstate(exc) == PG_UNIQUE_VIOLATION:
                raise UserAlreadyExistsError() from exc
            raise

    async def set_initial_password(
        self, user_id: UUID, password_hash: str
    ) -> bool:
        updated: UUID | None = await self.session.scalar(
            update(User)
            .where(User.uid == user_id, User.password_hash.is_(None))
            .values(password_hash=password_hash)
            .returning(User.uid)
        )
        return updated is not None

    async def delete(self, user: User) -> None:
        try:
            async with self.session.begin_nested():
                await self.session.delete(user)
        except IntegrityError as exc:
            if get_sqlstate(exc) in (PG_FOREIGN_KEY_VIOLATION, PG_RESTRICT_VIOLATION):
                raise ResourceInUseError() from exc
            raise

    async def delete_incomplete_before(self, cutoff_at: datetime) -> int:
        deleted: ScalarResult[UUID] = await self.session.scalars(
            delete(User)
            .where(User.password_hash.is_(None), User.created_at < cutoff_at)
            .returning(User.uid)
        )
        return len(deleted.all())
