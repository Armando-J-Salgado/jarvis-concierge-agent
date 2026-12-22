# jarvis.dates

Fechas: los calendarios del usuario en Jarvis (fase 3, plan § 5; D-065, D-067, D-071, D-072). Se leen con un Refresh del panel, se guardan en caché de 7 días y las escrituras de calendario actualizan la caché al instante.

## Archivos clave

- `model.py`: la ventana (`window_for`, D-067: desde medianoche de hoy hasta medianoche del día 7, `end` exclusivo), la zona (`zone_for`), `overlaps` (si un evento cae dentro de la ventana), `sort_events` (por día; los de todo el día primero dentro de su día) y la forma de caché (`Snapshot`, `snapshot_to_json`/`snapshot_from_json`).
- `calls.py`: las llamadas exactas. `list_calendars` sin argumentos; `list_events` con `calendarId`, `startTime`/`endTime` en hora local **sin desfase ni `Z`**, `orderBy: startTime` y `pageToken` en las páginas siguientes.
- `service.py`: `DatesService`. `refresh()` (lote exacto en dos pasos), `panel_data()` (el contrato de abajo), `principal_id()` y `zone()` (internos), `learn_principal(call, response)` (aprende el principal de una llamada dirigida a `primary`, D-072), `cached_event(calendar, event)` (la entrada de la caché, para la foto de una edición), `note_write(call, response)` (escrituras).
- `proposals.py`: `event_handlers(registry)`, el handler de `mcp__jarvis__event_propose` (D-052). Registra una propuesta con la `create_event` exacta que recibe y responde en seguida; no llama al conector. `proposal_name(arguments)` da el nombre en inglés (`Create Team sync with 2 guests, Wed 23 Dec 10:00`): cuenta los invitados y enmascara la parte local de cualquier correo del título.
- `photos.py`: `EventPhotos` (D-068). Guarda la foto de un evento (sus campos editables) desde la respuesta de `get_event`, `create_event` o `update_event`, en la tabla `calendar_snapshots` (migración 6), y la lee para editar y deshacer: si no hay foto guardada, usa la entrada de la caché de Fechas.
- Lectores de la forma real (plan § 1.3) en `tools/responses.py`: `calendar_list`, `calendar_events`, `calendar_event`, `calendar_written_to`, `calendar_organizer_email`, `canonical_calendar_id`.

## Refresh

1. `list_calendars` (un lote). Si falla o no se entiende, la caché no cambia y la respuesta trae `ok: false`.
2. Calendarios visibles = los de `list_calendars` menos los excluidos en `calendario.yaml` (`exclude`, por id o por nombre exacto; D-065). Un `list_events` por calendario visible en cada ronda, con la ventana de D-067, hasta **3 páginas** por calendario (`nextPageToken`).
3. Un calendario que falla (lote no ejecutado, error de conector o respuesta ilegible) queda con `error: "read_failed"` y sin eventos; los demás se muestran.
4. Éxito: se reemplaza la caché y se publica el panel `dates`. Nunca al abrir el dashboard (D-057, D-071); la ruta es `POST /dates/refresh`.

**Calendario principal.** Es la entrada de `list_calendars` cuyo `id` es igual a su `summary` (el principal tiene su correo como nombre). Su `timeZone` marca la zona de la ventana y de la caché. Las zonas salen de la base IANA que trae el paquete `tzdata` (D-073, `ZoneInfo`, horario de verano incluido). Sin dato, o con una zona que no existe, se usa `America/El_Salvador` (El Salvador no tiene horario de verano desde 2017).

**Identificador del principal (D-072).** `primary`, la ausencia de `calendarId` y el id resuelto del principal son el mismo calendario. El id se resuelve así: el `organizer.email` de la respuesta de escritura cuando `organizer.self` es `true`, o la entrada del Refresh anterior. Si no se puede resolver, la caché guarda `primary`. Las comparaciones usan `canonical_calendar_id` (en `tools/responses.py`).

**Regla de claves del principal (corrección de la fase 3).** Una llamada dirigida al principal (`calendarId` ausente o `primary`) se guarda y se busca siempre con `canonical_calendar_id(id, principal)`, también cuando el principal se acaba de aprender. El principal se aprende de `organizer.email` cuando `organizer.self` es `true` en la respuesta de una llamada de calendario dirigida a `primary` (`learned_principal`; `DatesService.learn_principal`, que `app.py` llama antes de guardar la foto y la caché). Se guarda en la caché (clave `dates.principal`) y el Refresh, si nombra el principal, prevalece. Así la foto de una creación sin `calendarId` y la búsqueda de la edición usan la misma clave aunque no haya habido Refresh. Una foto guardada como `primary` antes de conocer el principal también se encuentra (`EventPhotos.lookup`). Nunca se loguea el correo del principal.

## Escrituras (D-071)

- `create_event` (con respuesta legible): agrega el evento a la caché si cae dentro de la ventana guardada. Si cae fuera, la caché no cambia y no se publica panel. Si el calendario no está entre los visibles (excluido o desconocido), no cambia nada.
- `delete_event` con `status: "cancelled"`: quita el evento cuando coinciden el par (calendario, evento); el mismo `eventId` en otro calendario no se toca.
- Sin caché previa no se hace nada: el siguiente Refresh llena el panel.
- Un evento recurrente se agrega como su maestro (la respuesta de creación); las instancias aparecen con el siguiente Refresh.
- `event_propose` no escribe nada: registra una propuesta. Al aceptarla, su `create_event` exacto llega aquí como cualquier creación (`note_write`), y el panel se actualiza al instante (D-071).
- `update_event` (editar, D-068 y D-071): quita el par (calendario, evento) de la caché y lo agrega de nuevo con la respuesta, solo si cae dentro de la ventana. Si la edición lo saca de la ventana, desaparece. Publica `panel` solo si la caché cambió. Sin caché, no hace nada.

## Contrato de `GET /dates` (también el panel `dates`)

```json
{
  "updated_at": "2026-12-22T15:00:00-06:00",   // str | null: cuándo se leyó por última vez; null sin caché
  "timezone": "America/El_Salvador",            // str: zona del calendario principal
  "window": {"start": "2026-12-22T00:00:00-06:00", "end": "2026-12-29T00:00:00-06:00"},  // end exclusivo
  "calendars": [
    {"id": "principal@…", "name": "principal@…", "primary": true, "error": null},
    {"id": "…", "name": "Jarvis Test", "primary": false, "error": "read_failed"}
  ],
  "events": [
    {"id": "…", "calendar_id": "…", "calendar_name": "…", "title": "…",
     "start": "2026-12-23T10:00:00-06:00", "end": "2026-12-23T10:30:00-06:00",
     "all_day": false, "meet_url": "https://meet.google.com/…" , "html_link": "…",
     "location": null, "status": "confirmed", "recurring_event_id": null}
  ]
}
```

- `events`: ordenados por día, con los de todo el día primero dentro de su día y luego por inicio. Con `all_day: true`, `start` es una fecha `AAAA-MM-DD` y `end` es la fecha exclusiva que manda el conector.
- Los cancelados se descartan. Un evento sin id o sin inicio/fin legible se descarta y se cuenta (nunca se loguea). La descripción no sale.
- `error`: código fijo (`read_failed`, `unreadable`) o `null`. Los calendarios excluidos no aparecen.
- No hay bandera `stale`: si `list_calendars` falla, el panel conserva la última lectura y `updated_at` dice cuándo fue (pendiente de decidir con el Orchestrator).

## Cómo probar

Desde `backend/`:

```powershell
uv run pytest tests/test_tools_calendar.py                 # lectores de la forma real (fixtures de tests/fixtures/calendar)
uv run pytest tests/test_dates_model.py                     # zonas reales (tzdata) y respaldo El Salvador
uv run pytest tests/test_dates_service.py                   # Refresh, ventana, exclusiones, paginación, escrituras
uv run pytest tests/test_dates_photos.py                    # fotos de eventos: guardado, respaldo en caché, fallo de guardado, principal aprendido
uv run pytest -m integration tests/integration/test_calendar_primary_e2e.py   # production sin Refresh: crear, editar y deshacer en el principal (D-070, D-074)
uv run pytest tests/test_actions_registry.py tests/test_store.py   # par (calendario, evento) de D-072 y migraciones 5 y 6
uv run pytest -m integration tests/integration/test_dates_e2e.py   # servidor real con FakeBrain: Refresh, crear, deshacer
uv run pytest -m integration tests/integration/test_calendar_flow_e2e.py   # Refresh, crear, editar, deshacer edición y creación (staging)
uv run pytest tests/test_dates_proposals.py tests/test_actions_proposals.py   # propuesta con invitados: nombre, handler, aceptar, rechazar, fallo
uv run pytest -m integration tests/integration/test_event_proposal_e2e.py   # orden con invitados: propuesta, aceptar, Fechas, deshacer, rechazar (staging)
```

Todo corre contra `FakeBrain` y fixtures con placeholders; ninguna prueba toca Google Calendar.
