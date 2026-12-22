from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging_config import get_logger
from app.models import User
from app.repositories.user import UserRepository
from app.schemas import ProfileUpdate, UserResponse

logger = get_logger(__name__)


class UserService:
    def __init__(self, session: AsyncSession, users: UserRepository) -> None:
        self._session: AsyncSession = session
        self._users: UserRepository = users

    async def update_profile(self, info: ProfileUpdate, user: User) -> UserResponse:
        changes = info.model_dump(exclude_unset=True)
        if changes:
            for field, value in changes.items():
                setattr(user, field, value)
            await self._session.commit()
            logger.info("profile updated", user_id=user.uid)
        return UserResponse.model_validate(user)

    async def delete(self, user: User) -> None:
        user_id: UUID = user.uid
        await self._users.delete(user)
        await self._session.commit()
        logger.info("user deleted", user_id=user_id)
