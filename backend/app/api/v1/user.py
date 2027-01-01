from app.api.deps import CurrentUserDep
from app.core.rate_limit import limiter
from app.schemas import UserResponse
from fastapi import APIRouter, Request

users_router = APIRouter(prefix="/users", tags=["users"])


@users_router.get(path="/me", response_model=UserResponse)
@limiter.limit("120/minute")
async def read_me(request: Request, user: CurrentUserDep) -> UserResponse:
    return UserResponse.model_validate(user)
