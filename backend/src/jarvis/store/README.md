# jarvis.store

Almacén local en SQLite (D-044): `data/jarvis.db`, modo WAL, `foreign_keys=ON`.

## Archivos clave

- `db.py`: `connect(path)` abre la base con los pragmas y crea la carpeta si falta. Autocommit activo; las transacciones son explícitas.
- `migrations.py`: `MIGRATIONS` (versión 1 con las tablas `meta`, `actions`, `observed_resources`, `cache`, `queue` y `progress`; versión 2 con la columna `actions.reason`, `TEXT NULL`; versión 3 reconstruye `queue` para admitir el estado `syncing`, plan § 6; versión 4 crea `production_observed_resources`, procedencia de production separada de la de staging, D-064; versión 5 agrega `actions.calendar_id` y `actions.event_id` (el par de un evento creado, D-072, rellenado desde las inversas de borrado: sin `calendarId` queda `primary`); versión 6 crea `calendar_snapshots` (fotos de eventos, D-068: `calendar_id` canónico, `event_id`, `fields_json` solo con los campos editables); versión 7 crea `mail_state` (una fila: la marca de la última pasada de correo, sus IDs vistos, conteos, `more` y etiquetas que faltan, D-083) y `mail_triage` (una fila por mensaje decidido: id, pasada, clase, origen, etiquetas aplicadas y estado, sin remitente ni asunto), y `migrate(conn)`. Aplica lo pendiente en una sola transacción, registra `schema_version` en `meta` y es idempotente.
- `repositories.py`: un repositorio por tabla con dataclasses tipadas. Todas las consultas van parametrizadas.
- `ActionsRepository.transition(id, expected, new, reason=None)`: compare-and-set del estado (`UPDATE … WHERE id=? AND status=?`); devuelve `False` si el estado ya no es `expected`. El motivo se guarda con el estado nuevo (`NULL` si no hay): una transición sin motivo lo borra. El motivo es siempre un código (una `rule` del filtro o un motivo fijo), nunca texto de un conector. `set_inverse(id, json)` guarda la inversa de una propuesta aceptada.
- `CalendarSnapshotsRepository` (fotos de eventos, D-068): `put(calendar_id, event_id, fields_json)` reemplaza la foto; `get` devuelve `None` si la tabla falta o no se puede leer (falla cerrado: sin foto no hay edición). `put` puede lanzar `sqlite3.Error`; quien guarda lo registra sin contenido.
- `QueueRepository` (cola local de TO-DOs, plan § 6): `enqueue`, `get`, `list_by_status`, `set_status`; y para la cola de cambios `list_open(kind)` (pendientes y fallidos, en orden), `update(id, status, payload_json)` (coalescer un cambio) y `delete(id)` (cancelar un cambio que volvió a su estado original). Un cambio por TO-DO: `todos.service` lo guarda con `kind = "todo_status"`.
- Migración 8 (D-082, D-087): `actions` se reconstruye (SQLite no cambia un `CHECK`) con el tipo `question`, los estados `answered` y `dismissed`, y las columnas de una pregunta (`message_id`, `sender`, `subject`, `snippet`, `options_json`, `answer`). `ActionsRepository.add(..., message_id=..., options=...)`, `pending_question_for(message_id)` (sin duplicados), `annotate_pending(id, reason)` (la pregunta sigue `pending` con el motivo de un intento fallido) y `transition(..., answer=...)`.
- `ObservedResourcesRepository.has(type, id)`: si un ID observado dentro del sandbox ya está registrado (lo usa `jarvis.tools.provenance`, D-043).

## Cómo probar

Desde `backend/`: `uv run pytest tests/test_store.py`. Los tests usan `tmp_path`; nunca tocan `data/` real.
