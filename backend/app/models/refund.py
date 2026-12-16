import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import (
    MAX_PAYMENT_REFERENCE_LENGTH,
    MONEY_PRECISION,
    MONEY_SCALE,
)
from app.core.enums import RefundStatus
from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.reservation import Reservation
from app.models.seat import Seat


class Refund(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "refunds"

    reservation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(Reservation.uid, ondelete="RESTRICT"), index=True
    )
    seat_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(Seat.uid, ondelete="RESTRICT")
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(MONEY_PRECISION, MONEY_SCALE))
    status: Mapped[RefundStatus] = mapped_column(
        default=RefundStatus.PENDING,
        server_default=RefundStatus.PENDING.value,
    )
    refund_reference: Mapped[str | None] = mapped_column(
        String(MAX_PAYMENT_REFERENCE_LENGTH), unique=True
    )
    reason: Mapped[str | None] = mapped_column(String(255))

    reservation: Mapped[Reservation] = relationship(back_populates="refunds")

    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint(amount > 0, name="amount_positive"),
        CheckConstraint(
            (status != RefundStatus.COMPLETED.value) | (refund_reference.is_not(None)),
            name="completed_has_reference",
        ),
    )
