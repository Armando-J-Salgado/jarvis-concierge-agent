"""EventBus: synchronous publish, per-subscriber bounded queues, last status and quota (D-046)."""

from datetime import UTC, datetime
from typing import Literal

from jarvis.events.bus import EventBus, Subscription
from jarvis.events.schema import (
    QuotaEvent,
    QuotaPayload,
    StatusEvent,
    StatusPayload,
    TextEvent,
    TextPayload,
)

TS = datetime(2026, 12, 16, 10, 30, tzinfo=UTC)


def _text(delta: str) -> TextEvent:
    return TextEvent(command_id="c", ts=TS, payload=TextPayload(delta=delta))


def _status(state: Literal["idle", "queued", "thinking", "acting"]) -> StatusEvent:
    return StatusEvent(command_id=None, ts=TS, payload=StatusPayload(state=state, position=None))


def _quota(five: float) -> QuotaEvent:
    return QuotaEvent(
        command_id=None,
        ts=TS,
        payload=QuotaPayload(
            five_hour_pct=five,
            seven_day_pct=None,
            five_hour_resets_at=None,
            seven_day_resets_at=None,
        ),
    )


def test_subscriber_receives_published_events_in_order() -> None:
    bus = EventBus()
    subscription = bus.subscribe()

    bus.publish(_text("a"))
    bus.publish(_text("b"))

    assert subscription.queue.get_nowait() == _text("a")
    assert subscription.queue.get_nowait() == _text("b")


def test_publish_reaches_every_subscriber() -> None:
    bus = EventBus()
    first = bus.subscribe()
    second = bus.subscribe()

    bus.publish(_text("x"))

    assert first.queue.get_nowait() == _text("x")
    assert second.queue.get_nowait() == _text("x")


def test_unsubscribed_client_gets_nothing_more() -> None:
    bus = EventBus()
    subscription = bus.subscribe()
    bus.unsubscribe(subscription)

    bus.publish(_text("x"))

    assert subscription.queue.empty()
    assert bus.subscriber_count == 0


def test_slow_subscriber_is_dropped_without_blocking_the_others() -> None:
    bus = EventBus(maxsize=2)
    slow = bus.subscribe()
    fast = bus.subscribe()
    received: list[str] = []

    for delta in ("1", "2", "3", "4"):
        bus.publish(_text(delta))
        received.append(_drain_text(fast))

    assert received == ["1", "2", "3", "4"]
    assert slow.dropped is True
    assert bus.subscriber_count == 1


def test_dropped_subscriber_is_told_to_disconnect() -> None:
    bus = EventBus(maxsize=1)
    slow = bus.subscribe()

    bus.publish(_text("1"))
    bus.publish(_text("2"))

    assert slow.queue.get_nowait() is None


def test_publish_never_raises_even_when_every_queue_is_full() -> None:
    bus = EventBus(maxsize=1)
    bus.subscribe()

    for delta in ("1", "2", "3"):
        bus.publish(_text(delta))


def test_snapshot_holds_the_last_status_and_the_last_quota() -> None:
    bus = EventBus()
    bus.publish(_status("thinking"))
    bus.publish(_quota(10.0))
    bus.publish(_status("idle"))

    assert bus.snapshot() == [_quota(10.0), _status("idle")]


def test_snapshot_is_empty_before_any_status_or_quota() -> None:
    bus = EventBus()
    bus.publish(_text("only text is not replayed"))

    assert bus.snapshot() == []


def test_last_quota_is_replaced_by_the_newest_one() -> None:
    bus = EventBus()
    bus.publish(_quota(10.0))
    bus.publish(_quota(55.0))

    assert bus.last_quota == _quota(55.0)


def _drain_text(subscription: Subscription) -> str:
    event = subscription.queue.get_nowait()
    assert isinstance(event, TextEvent)
    return event.payload.delta
