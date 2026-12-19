"""``WS /ws?token=`` or ``?ticket=``: every event of every order, after the last quota and last
status (D-046).

The token (``?token=``) or the one-time ticket (``?ticket=``, D-063) is checked before ``accept``:
a wrong, missing, used or expired one closes the socket with code 1008 and the handshake is
refused (the client never gets a session). The handshake's ``Host`` and ``Origin`` are checked
before this route, in the middleware.

Each client has its own bus subscription. If the bus drops it (its queue was full), the route
closes the socket with code 1013 ("try again later"). A client that disconnects ends the route.
"""

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from jarvis.api.security import token_matches
from jarvis.api.state import Services, get_services
from jarvis.events.bus import Subscription
from jarvis.events.schema import Event

WS_AUTH_FAILED = 1008
WS_DROPPED = 1013

router = APIRouter()


def _admitted(services: Services, token: str | None, ticket: str | None) -> bool:
    """A ticket (D-063) decides when it is given; otherwise the token does (D-046)."""
    if ticket is not None:
        return services.tickets.redeem(ticket)
    return token_matches(token, services.token)


@router.websocket("/ws")
async def events_socket(
    websocket: WebSocket, token: str | None = None, ticket: str | None = None
) -> None:
    services = get_services(websocket)
    if not _admitted(services, token, ticket):
        await websocket.close(code=WS_AUTH_FAILED)
        return
    await websocket.accept()

    # Subscribe and take the replay in the same synchronous step: nothing is lost or repeated.
    subscription = services.bus.subscribe()
    replay = services.bus.snapshot()
    try:
        for event in replay:
            await websocket.send_text(event.model_dump_json())
        await _pump(websocket, subscription)
    except WebSocketDisconnect:
        return
    finally:
        services.bus.unsubscribe(subscription)


async def _pump(websocket: WebSocket, subscription: Subscription) -> None:
    """Send events as they come until the client leaves or the bus drops this subscriber."""
    gone = asyncio.create_task(_until_disconnect(websocket))
    getter: asyncio.Task[Event | None] | None = None
    try:
        while True:
            if getter is None:
                getter = asyncio.create_task(subscription.queue.get())
            await asyncio.wait({getter, gone}, return_when=asyncio.FIRST_COMPLETED)
            if gone.done():
                return
            event = getter.result()
            getter = None
            if event is None:
                await websocket.close(code=WS_DROPPED)
                return
            await websocket.send_text(event.model_dump_json())
    finally:
        gone.cancel()
        if getter is not None:
            getter.cancel()


async def _until_disconnect(websocket: WebSocket) -> None:
    """Read and ignore what the client sends; return when it disconnects."""
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return
