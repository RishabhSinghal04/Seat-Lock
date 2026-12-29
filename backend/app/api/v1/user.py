from app.api.deps import CurrentUserDep
from app.schemas import UserResponse
from fastapi import APIRouter

users_router = APIRouter(prefix="/users", tags=["users"])


@users_router.get(path="/me", response_model=UserResponse)
async def read_me(user: CurrentUserDep) -> UserResponse :
    return UserResponse.model_validate(user)
