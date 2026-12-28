# jarvis.events

Sobre de eventos que el backend envía por el WebSocket (versión 1) y el bus en memoria que lo reparte entre los clientes conectados. No conoce HTTP ni el cerebro: la traducción de `BrainEvent` y de cambios de acciones a eventos vive en `jarvis.api`.

## Sobre

```json
{"v": 1, "type": "status", "command_id": "3f9c…" | null, "ts": "2026-12-16T10:30:00Z", "payload": {…}}
```

| Tipo | Payload | Notas |
| --- | --- | --- |
| `status` | `state` (`idle`, `queued`, `thinking`, `acting`), `position`, `step` | `position` solo en `queued`. `idle` llega con `command_id: null`. `step` (`calendar`, `mail`, `todos`, `news`, `writing`, o `null`) solo viene con `acting` de una lectura de una orden o de una parte del resumen diario (D-121); es un literal fijo, nunca contenido. `step` es opcional: los clientes que no lo leen siguen igual |
| `text` | `delta` | Respuesta por partes |
| `tool` | `name`, `allowed`, `reason`, `rule` | Nunca argumentos ni el texto de la orden (D-050) |
| `action` | `action_id`, `action_type`, `status`, `capability`, `description`, `reason` | Solo identificadores y estado |
| `quota` | `five_hour_pct`, `seven_day_pct`, `five_hour_resets_at`, `seven_day_resets_at` | |
| `error` | `kind`, `message` | `message` fijo en inglés (D-051) |
| `done` | `session_id` (opcional) | |
| `panel` | `panel`, `data` | Definido para la fase 2; nada lo emite todavía |

Los modelos son pydantic con `extra="forbid"`: un campo de más (por ejemplo, `input` en un `tool`) no valida. `ts` debe llevar zona horaria. El reloj se inyecta (`Clock`, `utc_now`).

## Archivos clave

- `schema.py`: `StatusEvent`, `TextEvent`, … y sus payloads; `Event` es la unión discriminada por `type`; `utc_now`.
- `bus.py`: `EventBus` y `Subscription`.
  - `publish(event)` es síncrono y no bloquea: hace `put_nowait` en la cola de cada suscriptor (256 por defecto). Si la cola de uno se llena, ese suscriptor se **desconecta** (su cola se vacía y recibe `None`) y los demás siguen.
  - Guarda el último `status` y el último `quota`. `snapshot()` los devuelve para quien se conecta después.

## Cómo probar

Desde `backend/`:

```powershell
uv run pytest tests/test_events_schema.py tests/test_events_bus.py
```

## Relación con otras piezas

- `jarvis.api.command_queue` produce los eventos a partir de `BrainEvent` y de `ActionChange`.
- `jarvis.api.ws` los envía; `jarvis.api.routes` lee la última cuota del bus para `GET /quota`.
