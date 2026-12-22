from datetime import UTC, datetime
from enum import Enum, StrEnum
from typing import ClassVar, Self
from uuid import UUID, uuid7

from sqlalchemy import DateTime, MetaData, func, inspect
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.orm.state import InstanceState


def utc_now() -> datetime:
    return datetime.now(UTC)


def enum_values(enum_cls: type[StrEnum]) -> list[str]:
    return [member.value for member in enum_cls]


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map: ClassVar[dict[type, DateTime | SQLAlchemyEnum]] = {
        datetime: DateTime(timezone=True),
        Enum: SQLAlchemyEnum(Enum, native_enum=False, values_callable=enum_values),
    }

    def __repr__(self) -> str:
        state: InstanceState[Self] = inspect(self)
        state_identity = state.identity
        key: str = (
            "unsaved" if state_identity is None else ", ".join(map(str, state_identity))
        )
        return f"<{type(self).__name__} {key}>"


class UUIDPrimaryKeyMixin:
    uid: Mapped[UUID] = mapped_column("id", default=uuid7, primary_key=True)


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(
        default=utc_now, server_default=func.now()
    )


class TimestampMixin(CreatedAtMixin):
    updated_at: Mapped[datetime] = mapped_column(
        default=utc_now, server_default=func.now(), onupdate=utc_now
    )
