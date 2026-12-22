"""A chat order runs inside its mail pass (D-086): what it reads is observed, and the pass closes
when the order ends, even when the order fails."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, cast

from jarvis.api.command_queue import CommandQueue
from jarvis.brain.base import BrainEvent, BrainRequest, Done, Status
from jarvis.events.bus import EventBus
from jarvis.mail.passes import MailPasses


@contextmanager
def _pass_scope(passes: MailPasses) -> Iterator[None]:
    passes.open([])
    try:
        yield
    finally:
        passes.close()


class _Brain:
    """A brain that records whether a pass was open while the order ran, then answers or fails."""

    def __init__(self, passes: MailPasses, *, fail: bool = False) -> None:
        self._passes = passes
        self._fail = fail
        self.seen: list[bool] = []

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        self.seen.append(self._passes.current() is not None)
        if self._fail:
            raise RuntimeError("the brain failed")
        yield Status(state="thinking")
        yield Done(session_id=None)

    async def reset_session(self) -> None:
        """Nothing to reset."""

    async def aclose(self) -> None:
        """Nothing to close."""


async def _settle() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


async def test_an_order_sees_its_pass_open_and_the_pass_closes_after_it() -> None:
    passes = MailPasses()
    brain = _Brain(passes)
    queue = _queue(brain, passes)
    worker = asyncio.create_task(queue.run())

    queue.enqueue_command("hola")
    await _settle()
    worker.cancel()

    assert brain.seen == [True]
    assert passes.current() is None


async def test_the_pass_closes_when_the_order_fails() -> None:
    passes = MailPasses()
    queue = _queue(_Brain(passes, fail=True), passes)
    worker = asyncio.create_task(queue.run())

    queue.enqueue_command("hola")
    await _settle()
    worker.cancel()

    assert passes.current() is None


def _queue(brain: _Brain, passes: MailPasses) -> CommandQueue:
    return CommandQueue(
        EventBus(),
        brain,
        cast(Any, None),
        maxsize=20,
        clock=lambda: datetime.now(tz=UTC),
        order_scope=lambda: _pass_scope(passes),
    )
