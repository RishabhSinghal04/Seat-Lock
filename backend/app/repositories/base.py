from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

PG_RESTRICT_VIOLATION = "23001"
PG_NOT_NULL_VIOLATION = "23502"
PG_FOREIGN_KEY_VIOLATION = "23503"
PG_UNIQUE_VIOLATION = "23505"
PG_CHECK_VIOLATION = "23514"
PG_EXCLUSION_VIOLATION = "23P01"


def get_sqlstate(exc: IntegrityError) -> str | None:
    return _get_str_attribute(exc.orig, "sqlstate") or _get_str_attribute(
        exc.orig, "pgcode"
    )


def _get_str_attribute(obj: object, name: str) -> str | None:
    value: Any | None = getattr(obj, name, None)
    return value if isinstance(value, str) else None


class BaseRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
