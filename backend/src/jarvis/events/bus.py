"""In-memory event bus: one bounded queue per subscriber, synchronous and non-blocking publish.

``publish`` runs inside the SDK's reader (the ``PostToolUse`` hook), so it never waits: it uses
``put_nowait`` on each subscriber's queue. A subscriber whose queue is full is dropped: its
queue is emptied and a ``None`` marks the end, so its WebSocket closes. The others keep going.

The bus keeps the last ``status`` and the last ``quota`` so that a client that connects later
receives them on connect (the API replays them, see ``api/ws.py``).
"""

import asyncio
import logging
from typing import Final

from jarvis.events.schema import Event, QuotaEvent, StatusEvent

DEFAULT_SUBSCRIBER_QUEUE = 256
EVENTS_LOGGER = "jarvis.events"


class Subscription:
    """One client's queue. ``None`` in the queue means the bus dropped this client."""

    def __init__(self, maxsize: int) -> None:
        self.queue: asyncio.Queue[Event | None] = asyncio.Queue(maxsize=maxsize)
        self.dropped = False


class EventBus:
    def __init__(self, *, maxsize: int = DEFAULT_SUBSCRIBER_QUEUE) -> None:
        self._maxsize: Final = maxsize
        self._subscribers: set[Subscription] = set()
        self._last_status: StatusEvent | None = None
        self._last_quota: QuotaEvent | None = None
        self._logger = logging.getLogger(EVENTS_LOGGER)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    @property
    def last_quota(self) -> QuotaEvent | None:
        return self._last_quota

    @property
    def last_status(self) -> StatusEvent | None:
        return self._last_status

    def subscribe(self) -> Subscription:
        subscription = Subscription(self._maxsize)
        self._subscribers.add(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        self._subscribers.discard(subscription)

    def snapshot(self) -> list[Event]:
        """What a client gets on connect: the last quota, then the last status, if any."""
        replay: list[Event] = []
        if self._last_quota is not None:
            replay.append(self._last_quota)
        if self._last_status is not None:
            replay.append(self._last_status)
        return replay

    def publish(self, event: Event) -> None:
        """Deliver ``event`` to every subscriber. Never blocks and never raises."""
        if isinstance(event, StatusEvent):
            self._last_status = event
        elif isinstance(event, QuotaEvent):
            self._last_quota = event
        for subscription in list(self._subscribers):
            try:
                subscription.queue.put_nowait(event)
            except asyncio.QueueFull:
                self._drop(subscription)

    def _drop(self, subscription: Subscription) -> None:
        self._subscribers.discard(subscription)
        subscription.dropped = True
        while not subscription.queue.empty():
            subscription.queue.get_nowait()
        subscription.queue.put_nowait(None)
        self._logger.warning(
            "subscriber dropped: its queue was full", extra={"event": "bus", "reason": "queue_full"}
        )
