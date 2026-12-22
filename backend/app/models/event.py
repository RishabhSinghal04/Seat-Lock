from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import (
    MAX_CURRENCY_LENGTH,
    MAX_EVENT_NAME_LENGTH,
    MAX_ONLINE_URL_LENGTH,
    MAX_TIMEZONE_LENGTH,
)
from app.core.enums import EventFormat, EventStatus
from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.venue import Venue

if TYPE_CHECKING:
    from app.models.category import Category
    from app.models.reservation import Reservation
    from app.models.seat import Seat
    from app.models.user import User


class Event(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "events"

    event_name: Mapped[str] = mapped_column(String(MAX_EVENT_NAME_LENGTH))
    venue_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(Venue.uid, ondelete="RESTRICT"), index=True
    )
    event_format: Mapped[EventFormat] = mapped_column(
        default=EventFormat.IN_PERSON, server_default=EventFormat.IN_PERSON.value
    )
    starts_at: Mapped[datetime] = mapped_column(index=True)
    ends_at: Mapped[datetime] = mapped_column()
    # Service rule: create exactly "capacity" seat rows (named ONLINE-n if virtual)
    capacity: Mapped[int] = mapped_column()
    status: Mapped[EventStatus] = mapped_column(
        default=EventStatus.SCHEDULED, server_default=EventStatus.SCHEDULED.value
    )
    currency: Mapped[str] = mapped_column(String(MAX_CURRENCY_LENGTH))
    # Never return this in public responses, only users with a CONFIRMED reservation
    online_url: Mapped[str | None] = mapped_column(String(MAX_ONLINE_URL_LENGTH))
    timezone: Mapped[str] = mapped_column(String(MAX_TIMEZONE_LENGTH))

    venue: Mapped[Venue | None] = relationship(back_populates="events")
    organizers: Mapped[list[User]] = relationship(
        secondary="event_organizers",
        back_populates="organized_events",
        passive_deletes=True,
    )
    categories: Mapped[list[Category]] = relationship(
        secondary="event_categories", passive_deletes=True
    )
    reservations: Mapped[list[Reservation]] = relationship(
        back_populates="event", passive_deletes="all"
    )
    seats: Mapped[list[Seat]] = relationship(
        back_populates="event", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (
        CheckConstraint(capacity > 0, name="capacity_positive"),
        CheckConstraint(ends_at > starts_at, name="ends_after_start"),
        CheckConstraint(
            ((event_format == EventFormat.VIRTUAL.value) & (venue_id.is_(None)))
            | ((event_format != EventFormat.VIRTUAL.value) & venue_id.is_not(None)),
            name="venue_matches_event_format",
        ),
        CheckConstraint(
            (event_format == EventFormat.IN_PERSON.value) | (online_url.is_not(None)),
            name="online_has_url",
        ),
        CheckConstraint(
            func.length(currency) == MAX_CURRENCY_LENGTH, name="currency_iso_length"
        ),
        Index(
            "ix_upcoming_events",
            starts_at,
            postgresql_where=status == EventStatus.SCHEDULED.value,
        ),
    )
