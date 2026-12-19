"""One-time WebSocket tickets (D-063): a ticket works once, expires after 30 s, and the store keeps
only a bounded number of live tickets. The clock is injected, so expiry is tested without
sleeping."""

from datetime import UTC, datetime, timedelta

from jarvis.api.tickets import MAX_LIVE_TICKETS, TICKET_TTL, TicketStore


class FakeClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def test_ticket_lasts_thirty_seconds() -> None:
    assert timedelta(seconds=30) == TICKET_TTL


def test_a_fresh_ticket_is_accepted_once() -> None:
    store = TicketStore(FakeClock())
    ticket = store.issue()

    assert store.redeem(ticket) is True
    assert store.redeem(ticket) is False


def test_a_ticket_expires_after_its_ttl() -> None:
    clock = FakeClock()
    store = TicketStore(clock)
    ticket = store.issue()

    clock.advance(29.9)
    assert store.redeem(ticket) is True

    second = store.issue()
    clock.advance(30)
    assert store.redeem(second) is False


def test_an_unknown_or_missing_ticket_is_refused() -> None:
    store = TicketStore(FakeClock())
    store.issue()

    assert store.redeem("not-issued") is False
    assert store.redeem(None) is False


def test_tickets_are_random_url_safe_and_long() -> None:
    store = TicketStore(FakeClock())
    first = store.issue()
    second = store.issue()

    assert first != second
    assert len(first) >= 43  # 32 random bytes in URL-safe base64
    assert all(ch.isalnum() or ch in "-_" for ch in first)


def test_the_store_keeps_only_a_bounded_number_of_live_tickets() -> None:
    store = TicketStore(FakeClock())
    tickets = [store.issue() for _ in range(MAX_LIVE_TICKETS + 1)]

    assert store.redeem(tickets[0]) is False  # the oldest was discarded
    assert store.redeem(tickets[-1]) is True


def test_expired_tickets_do_not_count_toward_the_limit() -> None:
    clock = FakeClock()
    store = TicketStore(clock, max_live=2)
    old = store.issue()
    clock.advance(31)
    kept = [store.issue(), store.issue()]

    assert store.redeem(old) is False
    assert store.redeem(kept[0]) is True
    assert store.redeem(kept[1]) is True
