import logging
from pathlib import Path
from typing import Annotated, Final, Literal, Self

from pydantic import (
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.enums import SMTPSecurity

Environment = Literal["development", "testing", "production"]
NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

_BASE_DIR: Final[Path] = Path(__file__).resolve().parents[2]
_MIN_JWT_KEY_BYTES: Final[dict[str, int]] = {"HS256": 32, "HS384": 48, "HS512": 64}
_MIN_HMAC_KEY_BYTES: Final[int] = 32
_LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"localhost", "127.0.0.1", "::1"})


class _BaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
    )


class AuthConfig(_BaseSettings):
    JWT_KEY: SecretStr
    HMAC_KEY: SecretStr
    ALGORITHM: Literal["HS256", "HS384", "HS512"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(
        default=30, gt=0, description="Access token lifetime"
    )
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(
        default=7, gt=0, description="Refresh token lifetime"
    )
    SETUP_TOKEN_EXPIRE_MINUTES: int = Field(
        default=10, gt=0, description="Setup token lifetime"
    )
    LEEWAY_EXPIRE_SECONDS: int = Field(default=10, gt=0, description="Leeway")

    @model_validator(mode="after")
    def _check_key_length(self) -> Self:
        required: int = _MIN_JWT_KEY_BYTES[self.ALGORITHM]
        if len(self.JWT_KEY.get_secret_value().encode()) < required:
            raise ValueError(
                f"JWT_KEY must be at least {required} bytes for {self.ALGORITHM}."
            )
        if len(self.HMAC_KEY.get_secret_value().encode()) < _MIN_HMAC_KEY_BYTES:
            raise ValueError(f"HMAC_KEY must be at least {_MIN_HMAC_KEY_BYTES} bytes.")
        return self


class DatabaseConfig(_BaseSettings):
    DB_URL: SecretStr
    DB_POOL_SIZE: int = Field(default=5, ge=1, le=50)
    DB_MAX_OVERFLOW: int = Field(default=5, ge=0, le=50)
    DB_POOL_RECYCLE_SECONDS: int = Field(default=1800, gt=0)
    DB_ECHO: bool = Field(default=False)


class EmailConfig(_BaseSettings):
    EMAIL_DEMO_ENABLED: bool = False
    DEMO_ORIGINS: list[str] = []
    EMAIL_FROM_ADDRESS: EmailStr
    EMAIL_FROM_NAME: NonEmptyStr
    EMAIL_TIMEOUT_SECONDS: int = Field(default=10, gt=0, le=30)
    SMTP_HOST: str
    SMTP_PORT: int = Field(gt=0, le=65535)

    SMTP_USER: str = ""
    SMTP_PASSWORD: SecretStr = SecretStr("")
    SMTP_SECURITY: SMTPSecurity = SMTPSecurity.PLAINTEXT

    @property
    def use_tls(self) -> bool:
        return self.SMTP_SECURITY is SMTPSecurity.TLS

    @property
    def start_tls(self) -> bool:
        return self.SMTP_SECURITY is SMTPSecurity.STARTTLS

    @model_validator(mode="after")
    def _check_credentials(self) -> Self:
        has_user = bool(self.SMTP_USER)
        has_password = bool(self.SMTP_PASSWORD.get_secret_value())
        if has_user != has_password:
            raise ValueError("SMTP_USER and SMTP_PASSWORD must be set together.")
        if has_user and self.SMTP_SECURITY is SMTPSecurity.PLAINTEXT:
            raise ValueError("SMTP credentials require TLS.")
        return self


class LoggingConfig(_BaseSettings):
    LOG_FILE_PATH: Path | None = None
    LOG_BACKUP_COUNT: int = Field(default=0, ge=0, le=100)

    @field_validator("LOG_FILE_PATH", mode="before")
    @classmethod
    def _anchor_log_path(cls, value: Path | None) -> Path | None:
        if value is None or str(value).strip() == "":
            return None
        return _BASE_DIR / Path(str(value).strip())


class Config(AuthConfig, DatabaseConfig, EmailConfig, LoggingConfig):
    DEBUG: bool = False
    TESTING: bool = False
    ALLOWED_ORIGIN: str = ""

    @property
    def log_level(self) -> int:
        if self.DEBUG:
            return logging.DEBUG
        if self.TESTING:
            return logging.WARNING
        return logging.INFO

    @field_validator("ALLOWED_ORIGIN")
    @classmethod
    def _normalize_origin(cls, value: str) -> str:
        return value.strip().rstrip("/")


class DevelopmentConfig(Config):
    DEBUG: bool = True

    @model_validator(mode="after")
    def _require_log_file(self) -> Self:
        if self.LOG_FILE_PATH is None:
            raise ValueError("LOG_FILE_PATH is required in development.")
        return self


class ConfigTest(Config):
    model_config = SettingsConfigDict(env_file=_BASE_DIR / ".env.test")
    TESTING: bool = True


class ProductionConfig(Config):
    @model_validator(mode="after")
    def _check_production_safety(self) -> Self:
        if self.DEBUG or self.TESTING:
            raise ValueError("DEBUG or TESTING must be false.")
        if (
            self.SMTP_SECURITY is SMTPSecurity.PLAINTEXT
            and self.SMTP_HOST not in _LOOPBACK_HOSTS
        ):
            raise ValueError("Remote SMTP_HOST require SMTP_SECURITY=tls or starttls.")
        return self

    @field_validator("ALLOWED_ORIGIN")
    @classmethod
    def _reject_wildcard_origin(cls, origin: str) -> str:
        if origin == "*":
            raise ValueError("Wildcard origin is not allowed.")
        return origin


class _Bootstrap(_BaseSettings):
    ENVIRONMENT: Environment = "production"


_CONFIGS: Final[dict[Environment, type[Config]]] = {
    "development": DevelopmentConfig,
    "testing": ConfigTest,
    "production": ProductionConfig,
}


def get_config() -> Config:
    return _CONFIGS[_Bootstrap().ENVIRONMENT]()
