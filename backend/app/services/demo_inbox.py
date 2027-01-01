from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


@dataclass(frozen=True, slots=True)
class DemoEmail:
    subject: str
    body: str
    sent_at: datetime


class DemoInbox:
    """Stands in for SMTPMailer: stores emails instead of sending them."""

    def __init__(
        self,
        *,
        ttl: timedelta = timedelta(minutes=10),  # Old codes are hidden
        per_address: int = 10,  # Newest 10 per address
        max_addresses: int = 500,  # Caps memory use
    ) -> None:
        self._ttl: timedelta = ttl
        self._per_address: int = per_address
        self._max_addresses: int = max_addresses
        self._mail: OrderedDict[str, deque[DemoEmail]] = OrderedDict()

    async def send(
        self, *, to: str, subject: str, text: str, html: str | None = None
    ) -> None:
        key: str = to.strip().casefold()
        box: deque[DemoEmail] = self._mail.setdefault(
            key, deque(maxlen=self._per_address)
        )
        box.appendleft(DemoEmail(subject, text, datetime.now(UTC)))
        self._mail.move_to_end(key)
        if len(self._mail) > self._max_addresses:
            self._mail.popitem(last=False)

    def latest(self, to: str) -> list[DemoEmail]:
        cutoff: datetime = datetime.now(UTC) - self._ttl
        box: deque[DemoEmail] | tuple[()] = self._mail.get(to.strip().casefold(), ())
        return [mail for mail in box if mail.sent_at > cutoff]
