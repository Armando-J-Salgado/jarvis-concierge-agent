"""The conversation session of the SDK brain (D-039).

One live client holds the thread of the conversation. The session restarts (closes the client
and opens another, with no memory) when more than ``idle_seconds`` have passed since the last
order, or when ``reset`` is called. A client that fails to connect is never kept.

The clock is injected so that the idle rule can be tested without waiting.
"""

from collections.abc import AsyncIterable, AsyncIterator, Callable
from contextlib import suppress
from typing import Any, Protocol

from claude_agent_sdk import Message


class ClientLike(Protocol):
    """The part of ``ClaudeSDKClient`` that the brain uses."""

    async def connect(self, prompt: str | AsyncIterable[dict[str, Any]] | None = None) -> None: ...

    async def query(
        self, prompt: str | AsyncIterable[dict[str, Any]], session_id: str = "default"
    ) -> None: ...

    def receive_response(self) -> AsyncIterator[Message]: ...

    async def set_model(self, model: str | None = None) -> None: ...

    async def disconnect(self) -> None: ...


class SdkSession:
    def __init__(
        self,
        open_client: Callable[[str], ClientLike],
        *,
        idle_seconds: float,
        clock: Callable[[], float],
    ) -> None:
        self._open_client = open_client
        self._idle_seconds = idle_seconds
        self._clock = clock
        self._client: ClientLike | None = None
        self._model: str | None = None
        self._last_used: float | None = None

    async def acquire(self, model: str) -> ClientLike:
        """Return the live client for the next order, opening or restarting it if needed."""
        now = self._clock()
        idle = self._last_used is not None and now - self._last_used > self._idle_seconds
        if self._client is not None and idle:
            await self.discard()

        if self._client is None:
            client = self._open_client(model)
            try:
                await client.connect()
            except Exception:
                await _disconnect_quietly(client)
                raise
            self._client = client
            self._model = model
        elif model != self._model:
            await self._client.set_model(model)
            self._model = model

        self._last_used = now
        return self._client

    async def discard(self) -> None:
        """Close the live client, if any. The next ``acquire`` opens a new one."""
        client = self._client
        self._client = None
        self._model = None
        self._last_used = None
        if client is not None:
            await _disconnect_quietly(client)

    async def reset(self) -> None:
        await self.discard()

    async def aclose(self) -> None:
        await self.discard()


async def _disconnect_quietly(client: ClientLike) -> None:
    with suppress(Exception):
        await client.disconnect()
