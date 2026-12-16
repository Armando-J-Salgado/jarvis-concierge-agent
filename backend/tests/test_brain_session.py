import pytest
from claude_agent_sdk import ClaudeAgentOptions
from support_sdk import ScriptedClient

from jarvis.brain.session import ClientLike, SdkSession


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Factory:
    """Records every client the session opens, so the tests can see replacements."""

    def __init__(self, *, fail_connect: bool = False) -> None:
        self.clients: list[ScriptedClient] = []
        self.models: list[str] = []
        self._fail_connect = fail_connect

    def __call__(self, model: str) -> ClientLike:
        self.models.append(model)
        client = ScriptedClient(ClaudeAgentOptions(), fail_connect=self._fail_connect)
        self.clients.append(client)
        return client


def _session(factory: Factory, clock: Clock, idle_seconds: float = 1800.0) -> SdkSession:
    return SdkSession(factory, idle_seconds=idle_seconds, clock=clock)


async def test_first_acquire_opens_and_connects_one_client() -> None:
    factory = Factory()
    session = _session(factory, Clock())

    client = await session.acquire("sonnet")

    assert client is factory.clients[0]
    assert factory.clients[0].connected is True
    assert factory.models == ["sonnet"]


async def test_acquire_within_idle_time_reuses_the_client() -> None:
    factory = Factory()
    clock = Clock()
    session = _session(factory, clock)

    first = await session.acquire("sonnet")
    clock.now += 600
    second = await session.acquire("sonnet")

    assert first is second
    assert len(factory.clients) == 1


async def test_idle_time_over_the_limit_restarts_the_session() -> None:
    factory = Factory()
    clock = Clock()
    session = _session(factory, clock, idle_seconds=1800)

    old = await session.acquire("sonnet")
    clock.now += 1800.5
    new = await session.acquire("sonnet")

    assert new is not old
    assert factory.clients[0].disconnected is True
    assert factory.clients[1].connected is True


async def test_idle_time_exactly_at_the_limit_keeps_the_session() -> None:
    factory = Factory()
    clock = Clock()
    session = _session(factory, clock, idle_seconds=1800)

    old = await session.acquire("sonnet")
    clock.now += 1800
    new = await session.acquire("sonnet")

    assert new is old
    assert len(factory.clients) == 1


async def test_model_change_sets_it_on_the_live_client() -> None:
    factory = Factory()
    session = _session(factory, Clock())

    client = await session.acquire("sonnet")
    again = await session.acquire("haiku")

    assert again is client
    assert factory.clients[0].models == ["haiku"]
    assert len(factory.clients) == 1


async def test_discard_closes_the_client_and_the_next_acquire_opens_a_new_one() -> None:
    factory = Factory()
    session = _session(factory, Clock())

    old = await session.acquire("sonnet")
    await session.discard()
    new = await session.acquire("sonnet")

    assert old is factory.clients[0]
    assert factory.clients[0].disconnected is True
    assert new is factory.clients[1]


async def test_reset_forces_a_fresh_session() -> None:
    factory = Factory()
    session = _session(factory, Clock())

    old = await session.acquire("sonnet")
    await session.reset()
    new = await session.acquire("sonnet")

    assert old is factory.clients[0]
    assert factory.clients[0].disconnected is True
    assert new is factory.clients[1]


async def test_aclose_disconnects_and_allows_reopening() -> None:
    factory = Factory()
    session = _session(factory, Clock())

    await session.acquire("sonnet")
    await session.aclose()
    new = await session.acquire("sonnet")

    assert factory.clients[0].disconnected is True
    assert new is factory.clients[1]


async def test_failed_connect_raises_and_keeps_nothing() -> None:
    factory = Factory(fail_connect=True)
    session = _session(factory, Clock())

    with pytest.raises(RuntimeError):
        await session.acquire("sonnet")

    assert factory.clients[0].disconnected is True
    assert len(factory.clients) == 1
