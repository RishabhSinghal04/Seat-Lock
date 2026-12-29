from typing import Any

import pytest
from app.schemas.user import PasswordChange
from pydantic import ValidationError

STRONG = "Str0ng!Passw0rd#1"
OTHER = "An0ther!Passw0rd#2"


def _errors(payload: dict[str, Any]) -> list[Any]:
    with pytest.raises(ValidationError) as err:
        PasswordChange.model_validate(payload)
    return err.value.errors()


def test_change_accepts_a_different_matching_password() -> None:
    PasswordChange.model_validate(
        {"current_password": STRONG, "new_password": OTHER, "confirm_password": OTHER}
    )


def test_change_rejects_reusing_the_current_password() -> None:
    (error,) = _errors(
        {"current_password": STRONG, "new_password": STRONG, "confirm_password": STRONG}
    )
    assert error["type"] == "value_error" and "differ" in error["msg"]


def test_change_reports_the_mismatch_first() -> None:
    (error,) = _errors(  # reuse AND mismatch: one error, the mismatch
        {"current_password": STRONG, "new_password": STRONG, "confirm_password": "x"}
    )
    assert "do not match" in error["msg"]


def test_change_requires_the_current_password() -> None:
    (error,) = _errors({"new_password": OTHER, "confirm_password": OTHER})
    assert error["loc"] == ("current_password",)
