from app.api.v1.auth import auth_router
from app.api.v1.user import users_router
from fastapi import APIRouter

v1_router = APIRouter()
v1_router.include_router(auth_router)
v1_router.include_router(users_router)
