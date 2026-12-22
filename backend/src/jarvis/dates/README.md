# jarvis.dates

Fechas: los calendarios del usuario en Jarvis (fase 3, plan § 5; D-065, D-067, D-071, D-072). Se leen con un Refresh del panel, se guardan en caché de 7 días y las escrituras de calendario actualizan la caché al instante.

## Archivos clave

- `model.py`: la ventana (`window_for`, D-067: desde medianoche de hoy hasta medianoche del día 7, `end` exclusivo), la zona (`zone_for`), `overlaps` (si un evento cae dentro de la ventana), `sort_events` (por día; los de todo el día primero dentro de su día) y la forma de caché (`Snapshot`, `snapshot_to_json`/`snapshot_from_json`).
- `calls.py`: las llamadas exactas. `list_calendars` sin argumentos; `list_events` con `calendarId`, `startTime`/`endTime` en hora local **sin desfase ni `Z`**, `orderBy: startTime` y `pageToken` en las páginas siguientes.
- `service.py`: `DatesService`. `refresh()` (lote exacto en dos pasos), `panel_data()` (el contrato de abajo), `principal_id()` (interno, para D-072), `note_write(call, response)` (escrituras).
- Lectores de la forma real (plan § 1.3) en `tools/responses.py`: `calendar_list`, `calendar_events`, `calendar_event`, `calendar_written_to`, `calendar_organizer_email`, `canonical_calendar_id`.

## Refresh

1. `list_calendars` (un lote). Si falla o no se entiende, la caché no cambia y la respuesta trae `ok: false`.
2. Calendarios visibles = los de `list_calendars` menos los excluidos en `calendario.yaml` (`exclude`, por id o por nombre exacto; D-065). Un `list_events` por calendario visible en cada ronda, con la ventana de D-067, hasta **3 páginas** por calendario (`nextPageToken`).
3. Un calendario que falla (lote no ejecutado, error de conector o respuesta ilegible) queda con `error: "read_failed"` y sin eventos; los demás se muestran.
4. Éxito: se reemplaza la caché y se publica el panel `dates`. Nunca al abrir el dashboard (D-057, D-071); la ruta es `POST /dates/refresh`.

**Calendario principal.** Es la entrada de `list_calendars` cuyo `id` es igual a su `summary` (el principal tiene su correo como nombre). Su `timeZone` marca la zona de la ventana y de la caché. Las zonas salen de la base IANA que trae el paquete `tzdata` (D-073, `ZoneInfo`, horario de verano incluido). Sin dato, o con una zona que no existe, se usa `America/El_Salvador` (El Salvador no tiene horario de verano desde 2017).

**Identificador del principal (D-072).** `primary`, la ausencia de `calendarId` y el id resuelto del principal son el mismo calendario. El id se resuelve así: el `organizer.email` de la respuesta de escritura cuando `organizer.self` es `true`, o la entrada del Refresh anterior. Si no se puede resolver, la caché guarda `primary`. Las comparaciones usan `canonical_calendar_id` (en `tools/responses.py`).

## Escrituras (D-071)

- `create_event` (con respuesta legible): agrega el evento a la caché si cae dentro de la ventana guardada. Si cae fuera, la caché no cambia y no se publica panel. Si el calendario no está entre los visibles (excluido o desconocido), no cambia nada.
- `delete_event` con `status: "cancelled"`: quita el evento cuando coinciden el par (calendario, evento); el mismo `eventId` en otro calendario no se toca.
- Sin caché previa no se hace nada: el siguiente Refresh llena el panel.
- Un evento recurrente se agrega como su maestro (la respuesta de creación); las instancias aparecen con el siguiente Refresh.
- **Editar (`update_event`) no está todavía:** su punto de extensión es `_store_events` (reemplazar un evento = quitar el par y agregar el nuevo), que usará el encargo 2b.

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
uv run pytest tests/test_actions_registry.py tests/test_store.py   # par (calendario, evento) de D-072 y migración 5
uv run pytest -m integration tests/integration/test_dates_e2e.py   # servidor real con FakeBrain: Refresh, crear, deshacer
```

Todo corre contra `FakeBrain` y fixtures con placeholders; ninguna prueba toca Google Calendar.
