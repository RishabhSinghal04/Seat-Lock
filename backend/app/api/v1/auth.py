from app.api.deps import (
    AuthServiceDep,
    SessionServiceDep,
    SetupUserDep,
    no_store,
)
from app.schemas import (
    CodeConfirm,
    MessageResponse,
    NewPassword,
    PasswordForgot,
    PasswordReset,
    RefreshRequest,
    SetupTokenResponse,
    TokenResponse,
    UserLogin,
    UserSignup,
)
from fastapi import APIRouter, Depends, status

auth_router = APIRouter(prefix="/auth", tags=["auth"])


@auth_router.post(
    path="/signup", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED
)
async def signup(body: UserSignup, service: AuthServiceDep) -> MessageResponse:
    return await service.signup(body)


@auth_router.post(
    path="/verify-email",
    response_model=SetupTokenResponse,
    dependencies=[Depends(no_store)],
)
async def verify_email(
    body: CodeConfirm, service: AuthServiceDep
) -> SetupTokenResponse:
    return await service.verify_email(body)


@auth_router.post(
    path="/set-password", response_model=TokenResponse, dependencies=[Depends(no_store)]
)
async def set_password(
    body: NewPassword, user: SetupUserDep, service: AuthServiceDep
) -> TokenResponse:
    return await service.set_password(body, user)


@auth_router.post(
    path="/login", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED
)
async def login(body: UserLogin, service: AuthServiceDep) -> MessageResponse:
    return await service.login(body)


@auth_router.post(
    path="/verify-login-code",
    response_model=TokenResponse,
    dependencies=[Depends(no_store)],
)
async def verify_login_code(
    body: CodeConfirm, service: AuthServiceDep
) -> TokenResponse:
    return await service.verify_login_code(body)


@auth_router.post(
    path="/forgot-password",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def forgot_password(
    body: PasswordForgot, service: AuthServiceDep
) -> MessageResponse:
    return await service.forgot_password(body)


@auth_router.post(
    path="/reset-password",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
)
async def reset_password(
    body: PasswordReset, service: AuthServiceDep
) -> MessageResponse:
    return await service.reset_password(body)


@auth_router.post(
    path="/refresh", response_model=TokenResponse, dependencies=[Depends(no_store)]
)
async def refresh(body: RefreshRequest, service: SessionServiceDep) -> TokenResponse:
    return await service.refresh(body.refresh_token)


@auth_router.post(
    path="/logout", response_model=None, status_code=status.HTTP_204_NO_CONTENT
)
async def logout(body: RefreshRequest, service: SessionServiceDep) -> None:
    return await service.logout(body.refresh_token)
