import pytest
from app.schemas import NewPassword, PasswordChange, PasswordReset
from pydantic import ValidationError
from pydantic_core import ErrorDetails

STRONG = "Str0ng!Passw0rd#1"


def _errors(model: type, payload: dict[str, str]) -> list[ErrorDetails]:
    with pytest.raises(ValidationError) as err:
        model.model_validate(payload)
    return err.value.errors()


def test_matching_passwords_are_accepted() -> None:
    body: NewPassword = NewPassword.model_validate(
        {"new_password": STRONG, "confirm_password": STRONG}
    )
    assert body.new_password.get_secret_value() == STRONG


def test_mismatch_is_reported_on_confirm_password() -> None:
    (error,) = _errors(
        NewPassword, {"new_password": STRONG, "confirm_password": "different"}
    )
    assert error["msg"] == ("Value error, Passwords do not match.")
    assert error["type"] == "value_error"


def test_reset_validates_the_confirmation_too() -> None:
    errors: list[ErrorDetails] = _errors(
        PasswordReset,
        {
            "email": "a@example.com",
            "code": "123456",
            "new_password": STRONG,
            "confirm_password": "different",
        },
    )
    assert errors[0]["type"] == "value_error"


def test_change_rejects_reusing_the_current_password() -> None:
    errors: list[ErrorDetails] = _errors(
        PasswordChange,
        {
            "current_password": STRONG,
            "new_password": STRONG,
            "confirm_password": STRONG,
        },
    )
    assert errors[0]["type"] == "value_error"


def test_mismatch_is_a_form_level_error() -> None:
    (error,) = _errors(
        NewPassword, {"new_password": STRONG, "confirm_password": "different"}
    )
    assert error["loc"] == () and error["type"] == "value_error"
    assert "do not match" in error["msg"]


def test_a_weak_password_reports_only_its_own_error() -> None:
    errors: list[ErrorDetails] = _errors(NewPassword, {"new_password": "weak", "confirm_password": "other"})
    assert {e["loc"] for e in errors} == {("new_password",)}
