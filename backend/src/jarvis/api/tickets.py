"""One-time tickets for the event WebSocket (D-063).

The browser cannot send headers on a WebSocket handshake, so it asks ``POST /ws/ticket`` (protected
by the token like every route) and opens ``/ws?ticket=<ticket>``. A ticket is random, works once,
and expires after ``TICKET_TTL``. The store lives in memory and keeps at most ``MAX_LIVE_TICKETS``
live tickets: when a client asks for more, the oldest are discarded. Tickets are never logged.
"""

import secrets
from datetime import datetime, timedelta

from jarvis.events.schema import Clock

TICKET_TTL = timedelta(seconds=30)
MAX_LIVE_TICKETS = 32
TICKET_BYTES = 32


class TicketStore:
    def __init__(
        self,
        clock: Clock,
        *,
        ttl: timedelta = TICKET_TTL,
        max_live: int = MAX_LIVE_TICKETS,
    ) -> None:
        self._clock = clock
        self._ttl = ttl
        self._max_live = max_live
        # ticket -> the instant it expires; dict order is the order of issue.
        self._live: dict[str, datetime] = {}

    def issue(self) -> str:
        """A new ticket. Expired tickets go first, then the oldest if the limit is still reached."""
        now = self._clock()
        self._prune(now)
        while len(self._live) >= self._max_live:
            del self._live[next(iter(self._live))]
        ticket = secrets.token_urlsafe(TICKET_BYTES)
        self._live[ticket] = now + self._ttl
        return ticket

    def redeem(self, ticket: str | None) -> bool:
        """True once for a live ticket. A used, expired or unknown ticket is refused and gone."""
        if ticket is None:
            return False
        expires_at = self._live.pop(ticket, None)
        if expires_at is None:
            return False
        return self._clock() < expires_at

    def _prune(self, now: datetime) -> None:
        for ticket in [t for t, expires_at in self._live.items() if now >= expires_at]:
            del self._live[ticket]
