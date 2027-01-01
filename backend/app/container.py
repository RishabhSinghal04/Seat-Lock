from dataclasses import dataclass
from datetime import timedelta

from app.core.config import AuthConfig, Config, EmailConfig
from app.core.database import SessionMaker
from app.core.security import PasswordService, TokenHasher
from app.services.demo_inbox import DemoInbox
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
    demo_inbox: DemoInbox | None = None


def build_container(
    config: Config, session_maker: SessionMaker, password_service: PasswordService
) -> Container:
    mailer, demo_inbox = build_mailer(config)
    return Container(
        config=config,
        session_maker=session_maker,
        password_service=password_service,
        mailer=mailer,
        token_service=TokenService(build_jwt_settings(config)),
        token_hasher=build_token_hasher(config),
        demo_inbox=demo_inbox,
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


def build_mailer(email_config: EmailConfig) -> tuple[EmailSender, DemoInbox | None]:
    if email_config.EMAIL_DEMO_ENABLED:
        inbox = DemoInbox()
        return inbox, inbox
    return SMTPMailer(email_config), None


def build_token_hasher(auth_config: AuthConfig) -> TokenHasher:
    return TokenHasher(auth_config.HMAC_KEY.get_secret_value().encode())
