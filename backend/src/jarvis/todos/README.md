# jarvis.todos

Los TO-DOs de Notion en Jarvis (fase 2, plan § 6): se leen con Refresh, se guardan en caché, se marcan al instante en una cola local (clic u orden) y se sincronizan con Notion en lote, con fechas reales y deshacer.

## Modelo y vistas

- `model.py`: `Todo` (id, base, proyecto, nombre, estado `pending | in_progress | finished`, las cuatro fechas de D-002 como días, url), la forma de caché (`todo_to_json`/`todo_from_json`), el cambio en cola (`QueuedChange`, `Original`) y `as_status`.
- `parse.py`: convierte las filas (`NotionRow`) de la vista guardada en TO-DOs con `status_map` y `dates` de `fuentes-notion` v2. Las terminadas (`finished`) se descartan sin contarlas (D-060). Una fila que no se entiende (sin nombre, estado fuera del mapa, fecha ilegible) se **descarta y se cuenta**; nunca se loguea su contenido (D-050). Una relación `Project` que no resuelve deja el proyecto vacío sin descartar la fila.
- `views.py` (puro): `today(todos, now, tz)` = fin estimado ≤ hoy (los atrasados se marcan con `is_overdue`) más los `in_progress` sin fin estimado; `tomorrow(...)` = fin estimado mañana. Nunca `finished` (D-001). `now` y `tz` se inyectan.

## Lecturas de Notion (Refresh)

- `calls.py`: las llamadas exactas (`todos_query`, `projects_query`, `fetch_call`, `update_call`). Las formas son las capturadas en el sandbox (plan § 1.4). La paginación usa `data.start_cursor`.
- `service.py` → `TodosService.refresh()`: un lote exacto con una consulta de TO-DOs y otra de Projects (no terminados, `limit 100`). Mientras `has_more`, un lote más por página con el `next_cursor`. Tope de 50 páginas.
- **En staging**, si una base o su data source no están observados en el almacén, el primer lote empieza con un `notion-fetch` de esa base (plan § 6). En production no hace falta.
- Si una respuesta no se entiende o una llamada no se ejecuta, la caché **no se toca**, se marca `stale` y el panel lo dice.
- Éxito: guarda `todos` y `projects` (con la hora) y vuelve a aplicar la cola encima de la lectura fresca. Un cambio que ya es cierto en Notion se cancela.
- Quién la pide: la ruta `POST /todos/refresh`, la herramienta `todos_refresh` (una lectura: solo agenda un Refresh para después de la orden, nunca la espera; permitida también en production sin liberación, D-057) y, tras una orden de chat que escribió un TO-DO, un proyecto o una base de `fuentes-notion`, el `on_executed` del cerebro (D-057). Nunca al abrir el dashboard.

## Cola local y sincronización

- `TodosService.set_status(todo_id, status)`: la caché cambia **al instante** y la cola guarda el cambio (un cambio por TO-DO: el último gana; volver al estado original lo cancela). No llama a Notion. Clic, `POST /todos/{id}/status` y `todo_set_status` van por aquí.
- `sync.py` → `sync_pending`: lotes exactos de hasta **5** `notion-update-page` (`SYNC_BATCH_SIZE`). `Status` se escribe con el primer nombre del grupo del `status_map`. Al pasar a `in_progress` se escribe `Start (actual)` con hoy si estaba vacía; al pasar a `finished`, `End (actual)` con hoy si estaba vacía. Una fecha real ya existente nunca se pisa.
- La inversa de cada cambio pone el estado anterior (de la cola: el valor de Notion antes del primer cambio) y limpia las fechas que la sincronización escribió. Cada cambio subido queda **una vez** como acción `done` con su inversa (`ActionsRegistry.record_done`).
- Un fallo parcial no detiene a los demás. Una llamada `not_executed` o con error de conector deja su cambio `failed`, y se reintenta en la siguiente sincronización.
- Refresh lee cada base con su **vista guardada** `open_view_url` (modo `view`, `page_size` 100, paginación con `start_cursor`), no con `rows` ni `sql`: el cupo de consultas de esos dos modos del workspace se agota (D-060). Una consulta `failed` (el conector rechazó la llamada) deja la caché como estaba y marca `stale`, como cualquier fallo de Refresh.
- **En vuelo:** mientras su lote corre, la fila está `syncing`. Un `set_status` sobre ese TO-DO no la toca: el cambio nuevo queda en su propia fila pendiente, calculada contra lo que el lote dejará en Notion (`expected_after`). Al terminar el lote, la fila en vuelo se borra (subida) o pasa a `failed`; si el lote se cancela o falla, también pasa a `failed` antes de propagar el error.
- **Reinicio:** las filas `syncing` que dejó un proceso muerto vuelven a `failed` al arrancar (`recover_interrupted`) y se reenvían; la actualización es idempotente.
- Un refresco mientras hay un lote en vuelo muestra el estado en vuelo y no reajusta esas filas.
- Cuándo se sincroniza: `POST /todos/sync`; al arrancar si hay cambios pendientes; al cerrar la app, con un tiempo límite (`SHUTDOWN_SYNC_TIMEOUT`).
- Production sin liberación de `todos_notion` (D-028): las escrituras se rechazan (`WritesBlockedError`, código fijo en la ruta) y la sincronización no envía nada.

## Panel

`panel_data()` → `{today, tomorrow, updated_at, pending_sync, stale}`. Cada TO-DO sale con `id`, `name`, `project`, `status`, `end_estimated`, `overdue` y `url`. Se emite un evento `panel` (`panel: "todos"`) tras cada Refresh, cada cambio de estado y cada sincronización. Las herramientas locales reciben texto breve en inglés (`summary_text`).

## Archivos clave

- `service.py`: `TodosService`, errores (`WritesBlockedError`, `UnknownTodoError`, `InvalidStatusError`), `SHUTDOWN_SYNC_TIMEOUT`, `WRITES_BLOCKED_CODE` y `WRITES_BLOCKED_REASON`.
- `sync.py`: `sync_pending`, `build_plan` (llamada e inversa), `status_names`.
- `handlers.py`: `todo_handlers(service)`, los manejadores de `todos_list`, `todo_set_status` y `todos_refresh`.
- `calls.py`, `parse.py`, `views.py`, `model.py`: como se describe arriba.

## Cómo probar

Desde `backend/`:

```powershell
uv run pytest tests/test_todos_parse.py tests/test_todos_views.py                  # parseo con la fixture real y las vistas
uv run pytest tests/test_todos_service.py tests/test_todos_sync.py tests/test_todos_handlers.py   # Refresh, cola, sincronización, herramientas
uv run pytest tests/test_api_todos.py                                              # rutas y la regla de production
uv run pytest -m integration tests/integration/test_todos_e2e.py                   # refresh, marcar, sincronizar y deshacer (FakeBrain)
```

Todo corre contra `FakeBrain` o contra un ejecutor de lotes simulado (`tests/support_todos.py`); ninguna prueba toca Notion ni la cuenta.
