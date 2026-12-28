from dataclasses import dataclass
from datetime import timedelta

from app.core.config import AuthConfig, Config
from app.core.database import SessionMaker
from app.core.security import PasswordService, TokenHasher
from app.services.mailer import EmailSender, SMTPMailer
from app.services.token import JWTSettings, TokenService


@dataclass(frozen=True, slots=True)
class Container:
    config: Config
    session_maker: SessionMaker
    password_service: PasswordService
    mailer: EmailSender
    token_service: TokenService
    token_hasher: TokenHasher


def build_container(
    config: Config, session_maker: SessionMaker, password_service: PasswordService
) -> Container:
    return Container(
        config=config,
        session_maker=session_maker,
        password_service=password_service,
        mailer=SMTPMailer(config),
        token_service=TokenService(build_jwt_settings(config)),
        token_hasher=build_token_hasher(config),
    )


def build_jwt_settings(auth_config: AuthConfig) -> JWTSettings:
    return JWTSettings(
        key=auth_config.JWT_KEY.get_secret_value(),
        algorithm=auth_config.ALGORITHM,
        access_ttl=timedelta(minutes=auth_config.ACCESS_TOKEN_EXPIRE_MINUTES),
        refresh_ttl=timedelta(days=auth_config.REFRESH_TOKEN_EXPIRE_DAYS),
        setup_ttl=timedelta(minutes=auth_config.SETUP_TOKEN_EXPIRE_MINUTES),
        leeway=timedelta(seconds=auth_config.LEEWAY_EXPIRE_SECONDS),
    )


def build_token_hasher(auth_config: AuthConfig) -> TokenHasher:
    return TokenHasher(auth_config.HMAC_KEY.get_secret_value().encode())
