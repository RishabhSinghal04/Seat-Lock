from collections.abc import Callable
from typing import Final, Literal

import pytest
from app.core.config import (
    AuthConfig,
    Config,
    ConfigTest,
    DevelopmentConfig,
    ProductionConfig,
)
from pydantic import SecretStr, ValidationError
from pytest import MonkeyPatch

type EnvOverrides = dict[str, str]
type SetEnv = Callable[..., None]

COMMON_ENV: Final[EnvOverrides] = {
    "SMTP_HOST": "smtp.gmail.com",
    "SMTP_PORT": "587",
    "SMTP_USER": "your-email@gmail.com",
    "SMTP_PASSWORD": "app-password",
    "SMTP_SECURITY": "starttls",
    "EMAIL_TIMEOUT_SECONDS": "10",
    "EMAIL_FROM_ADDRESS": "your-email@gmail.com",
    "EMAIL_FROM_NAME": "SeatLock",
    "DB_URL": "postgresql+asyncpg://postgres:PostgreSQL@localhost:5432/test_database",
    "JWT_KEY": "your-minimum-32-characters-jwt-key-here",
    "HMAC_KEY": "your-minimum-32-characters-hmac-key-here",
    "ALGORITHM": "HS256",
    "ALLOWED_ORIGIN": "https://localhost:0000",
    "LOG_FILE_PATH": "logs/test.josnl",
    "LOG_SHIPPER_URL": "https://logs.example.com",
    "LOG_SHIPPER_TOKEN": "token",
}

ALL_CONFIGS: Final = (ProductionConfig, DevelopmentConfig, ConfigTest)


type Algorithm = Literal["HS256", "HS384", "HS512"]


# -- Fixtures and helpers --
@pytest.fixture(autouse=True)
def clean_env(monkeypatch: MonkeyPatch) -> None:
    """Remove real config env vars so tests only see what they set."""
    for name in {*Config.model_fields, "ENVIRONMENT"}:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def set_env(monkeypatch: MonkeyPatch) -> SetEnv:
    """Return a function that applies COMMON_ENV plus overrides, minus remove."""

    def _set_env(
        overrides: EnvOverrides | None = None, remove: tuple[str, ...] = ()
    ) -> None:
        env: EnvOverrides = {**COMMON_ENV, **(overrides or {})}
        for key in remove:
            env.pop(key, None)
        for key, value in env.items():
            monkeypatch.setenv(key, value)

    return _set_env


def load_production() -> ProductionConfig:
    return ProductionConfig(_env_file=None)


def load_testing() -> ConfigTest:
    return ConfigTest(_env_file=None)


def error_types(exc_info: pytest.ExceptionInfo[ValidationError]) -> dict[str, str]:
    return {str(e["loc"][0]): e["type"] for e in exc_info.value.errors() if e["loc"]}


# -- AuthConfig --
@pytest.mark.parametrize(
    ("algorithm", "required"), [("HS256", 32), ("HS384", 48), ("HS512", 64)]
)
def test_jwt_key_one_byte_short_rejected(algorithm: Algorithm, required: int) -> None:
    with pytest.raises(ValueError, match=f"JWT_KEY must be at least {required} bytes"):
        AuthConfig(
            _env_file=None,
            JWT_KEY=SecretStr("a" * (required - 1)),
            ALGORITHM=algorithm,
            HMAC_KEY=SecretStr("a" * 32),
        )


@pytest.mark.parametrize(
    ("algorithm", "required"), [("HS256", 32), ("HS384", 48), ("HS512", 64)]
)
def test_jwt_key_minimum_length_accepted(algorithm: Algorithm, required: int) -> None:
    AuthConfig(
        _env_file=None,
        JWT_KEY=SecretStr("a" * required),
        ALGORITHM=algorithm,
        HMAC_KEY=SecretStr("a" * 32),
    )


def test_hmac_key_one_byte_short_rejected(required: int = 32) -> None:
    with pytest.raises(
        ValueError, match=f"HMAC_KEY must be at least {required} bytes."
    ):
        AuthConfig(
            _env_file=None,
            JWT_KEY=SecretStr("a" * 32),
            HMAC_KEY=SecretStr("a" * (required - 1)),
        )


def test_hmac_key_minimum_length_accepted(required: int = 32) -> None:
    AuthConfig(
        _env_file=None, JWT_KEY=SecretStr("a" * 32), HMAC_KEY=SecretStr("a" * required)
    )


# -- Production only rules --
@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"DEBUG": "True", "Testing": "False"}, id="debug_only"),
        pytest.param({"debug": "False", "TESTING": "True"}, id="testing_only"),
        pytest.param({"DEBUG": "True", "Testing": "True"}, id="both"),
    ],
)
def test_production_forbids_debug_or_testing(
    set_env: SetEnv, overrides: EnvOverrides
) -> None:
    set_env(overrides)
    with pytest.raises(ValidationError, match="DEBUG or TESTING must be false"):
        load_production()


def test_production_forbids_wildcard_origin(set_env: SetEnv) -> None:
    set_env({"ALLOWED_ORIGIN": "*"})
    with pytest.raises(ValueError, match="Wildcard origin is not allowed"):
        load_production()


def test_production_forbids_plaintext_smtp(set_env: SetEnv) -> None:
    set_env({"SMTP_SECURITY": "plaintext"}, remove=("SMTP_USER", "SMTP_PASSWORD"))
    with pytest.raises(ValueError, match="Remote SMTP_HOST require"):
        load_production()


def test_production_allows_loopback_plaintext_smtp(set_env: SetEnv) -> None:
    set_env(
        {"SMTP_SECURITY": "plaintext", "SMTP_HOST": "localhost"},
        remove=("SMTP_USER", "SMTP_PASSWORD"),
    )
    load_production()


# -- SMTP Credentials --
@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param(
            {"SMTP_USER": "user@example.com", "SMTP_PASSWORD": ""}, id="no_password"
        ),
        pytest.param(
            {"SMTP_USER": "", "SMTP_PASSWORD": "SamplePassword"}, id="no_user"
        ),
    ],
)
def test_smtp_credentials_must_be_set_together(
    set_env: SetEnv, overrides: EnvOverrides
) -> None:
    set_env(overrides)
    with pytest.raises(
        ValueError, match="SMTP_USER and SMTP_PASSWORD must be set together"
    ):
        load_production()


def test_smtp_credentials_require_tls(set_env: SetEnv) -> None:
    set_env(
        {
            "SMTP_SECURITY": "plaintext",
            "SMTP_USER": "admin",
            "SMTP_PASSWORD": "password",
        },
    )
    with pytest.raises(ValueError, match="SMTP credentials require TLS"):
        load_production()


# -- Field level validation --
def test_misspelled_env_field(set_env: SetEnv) -> None:
    set_env({"SMTP_HOSTED": "smtp.gmail.com"}, remove=("SMTP_HOST",))
    with pytest.raises(ValidationError) as exc_info:
        load_production()
    assert error_types(exc_info)["SMTP_HOST"] == "missing"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        *[
            pytest.param("SMTP_PORT", value, id=f"port_{value}")
            for value in ["0", "-1", "65536"]
        ],
        *[
            pytest.param("EMAIL_TIMEOUT_SECONDS", value, id=f"timeout_{value}")
            for value in ["0", "-1", "30.1"]
        ],
        pytest.param("EMAIL_FROM_ADDRESS", "not-an-email", id="email_format"),
        *[
            pytest.param("EMAIL_FROM_NAME", value, id=f"from_name_{value!r}")
            for value in ["", "  "]
        ],
    ],
)
def test_invalid_field_value_rejected(set_env: SetEnv, field: str, value: str) -> None:
    set_env({field: value})
    with pytest.raises(ValidationError) as exc_info:
        load_production()
    assert field in error_types(exc_info)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        *[
            pytest.param("SMTP_PORT", value, id=f"port_{value}")
            for value in ["1", "65535"]
        ],
        *[
            pytest.param("EMAIL_TIMEOUT_SECONDS", value, id=f"timeout_{value}")
            for value in ["1", "30"]
        ],
    ],
)
def test_boundary_values_accepted(set_env: SetEnv, field: str, value: str) -> None:
    set_env({field: value})
    load_production()


# -- Token Credentials --
@pytest.mark.parametrize("config_cls", ALL_CONFIGS, ids=lambda c: c.__name__)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        (field, value)
        for field in (
            "ACCESS_TOKEN_EXPIRE_MINUTES",
            "REFRESH_TOKEN_EXPIRE_DAYS",
            "SETUP_TOKEN_EXPIRE_MINUTES",
            "LEEWAY_EXPIRE_SECONDS",
        )
        for value in ["0", "-1", ""]
    ],
    ids=lambda item: str(item),
)
def test_tokens(
    set_env: SetEnv, config_cls: type[Config], field: str, value: str
) -> None:
    set_env({field: value})
    with pytest.raises(ValidationError) as exc_info:
        config_cls(_env_file=None)
    assert field in error_types(exc_info)
