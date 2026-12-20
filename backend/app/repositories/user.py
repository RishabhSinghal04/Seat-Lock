import uuid
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.engine.result import ScalarResult

from app.core.exceptions.auth import UserAlreadyExistsError
from app.core.exceptions.user import ResourceInUseError
from app.models import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository):
    async def get_by_email(self, email: str) -> User | None:
        return await self.session.scalar(select(User).where(User.email == email))

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return await self.session.get(User, user_id)

    async def add(self, user: User) -> None:
        self.session.add(user)
        await self.flush_or_raise(UserAlreadyExistsError)

    async def set_initial_password(
        self, user_id: uuid.UUID, password_hash: str
    ) -> bool:
        updated: uuid.UUID | None = await self.session.scalar(
            update(User)
            .where(User.uid == user_id, User.password_hash.is_(None))
            .values(password_hash=password_hash)
            .returning(User.uid)
        )
        return updated is not None

    async def delete(self, user: User) -> None:
        await self.session.delete(user)
        await self.flush_or_raise(ResourceInUseError)

    async def delete_incomplete_before(self, cutoff_at: datetime) -> int:
        deleted: ScalarResult[uuid.UUID] = await self.session.scalars(
            delete(User)
            .where(User.password_hash.is_(None), User.created_at < cutoff_at)
            .returning(User.uid)
        )
        return len(deleted.all())
