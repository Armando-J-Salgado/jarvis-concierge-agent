# jarvis.actions

Registro de lo que Jarvis ejecuta y de lo que propone, y las operaciones para deshacer y aceptar (D-049). Cada escritura permitida queda registrada con su inversa; las acciones delicadas se presentan como propuestas que el usuario acepta o rechaza. Todo pasa por el filtro (`jarvis.tools`) y por el cerebro (`jarvis.brain`); este paquete no llama a ningún conector.

## Piezas y cableado

Dos piezas, sin dependencia circular:

```python
registry = ActionsRegistry(
    ActionsRepository(conn), clock=clock, publish=publish
)  # publish opcional
filter_ = ToolFilter(CATALOG, releases, provenance, registry.is_jarvis_event)  # D-037
brain = FakeBrain(cassettes, filter_, provenance, on_executed=registry.record_executed)
service = ActionsService(registry, brain, publish, clock=clock)
```

- `mail_context.py` (D-091): `MailContext(verb, sender, subject, reason)` (la forma del texto de una acción de correo), `sender_text` (nombre visible o dirección), `clip_subject` (espacios colapsados, 120 caracteres, `(no subject)` si está vacío) y `mail_verb(call)` (el verbo de una escritura de Gmail: `Moved to trash`, `Restored from trash`, `Marked as read`, `Moved to inbox`…).
- `registry.py` (`ActionsRegistry`, síncrono): `record_executed(call, response, ctx, *, batch_id=None, mail=None)` (hook `PostToolUse`; `mail` es el contexto de una escritura de correo que da la pasada o la limpieza), `record_done(call, inverse, description=None, *, mail=None)` (registro de la sincronización de TO-DOs y de la creación y finalización de proyectos, con la inversa que arma quien llama y, si se pasa, la descripción con el nombre), `is_jarvis_event(calendar_id, event_id)` (consulta del filtro, D-072; el par se guarda en `actions.calendar_id` y `actions.event_id`), `propose(call)` y `propose_calls(calls)` (propuesta de un lote, plan § 7), `get`, `transition`, `set_inverse`, y la lista de respuestas en contexto exact (`start_exact`, `take_exact` → lista en orden de ejecución, `inverse_for`). Una escritura de correo con foto de la pasada (`trash_message`, D-085) recibe la inversa con las etiquetas que la pasada leyó antes (`previous_labels`, `MailPasses.labels_before`); sin foto, no es deshacible. Una inversa puede ser un lote de dos llamadas (`untrash_message` y poner `INBOX`), y se guarda como lista JSON. Una edición de calendario (`update_event`, D-068) recibe su inversa al registrarse, con la foto que tenía el evento antes (`previous_photo`, que `app.py` toma de `EventPhotos.lookup`); `inverse_for` no la arma, porque después de la escritura la foto ya es la nueva.
- `service.py` (`ActionsService`, asíncrono): `undo`, `accept`, `reject`, `keep`, `keep_all` y `expire_stale`. Usa el registro y el cerebro. Publica cada cambio con `publish(ActionChange)`. El deshacer corre con `undo=True` (D-086): en production, las inversas de correo pasan sin pasada abierta, solo las llamadas del lote.
- `changes.py`: `ActionChange`, el mensaje que reciben ambos al publicar. Vive aparte para que el registro no importe el servicio (que importa el registro). `jarvis.actions.service` lo re-exporta.

## Contexto de las acciones de correo y Keep (fase 4, D-091)

- **Texto.** Una escritura de correo tiene `description` = su verbo (`Moved to trash`, `Marked as read`, `Labeled <etiqueta>`, `Restored from trash`), y guarda `sender` (nombre visible o dirección), `subject` (120) y `mail_reason`. La UI compone `verbo · remitente — asunto · motivo`. Una acción sin esos datos conserva la descripción genérica.
- **Origen.** El remitente y el asunto salen de la lectura de la misma pasada (`MailMessage`), nunca del modelo. El motivo sale de la decisión (`mail/context.py`): `<clase> rule` (una regla), `Promotions`/`Social` (la categoría de Gmail: el atajo de D-089 o la segunda señal de D-081), `<clase>` (el modelo) y `label rule` (una etiqueta propia). Una respuesta a una duda guarda `answered: <respuesta>`.
- **Escrituras del chat.** No tienen decisión, así que no tienen motivo. Si la pasada abierta leyó el mensaje (`ActionsRegistry(observed_message=MailPasses.message_of)`), toman remitente y asunto de esa lectura.
- **Keep (estado `kept`).** Solo una acción `executed` en `done`, con inversa y fuera de un lote, pasa a `kept` (`ActionsService.keep`, con su evento `action`). Después ya no se deshace (`undo` responde `invalid_state`), y sale de `GET /actions`. Los demás casos responden: `invalid_state`, `not_undoable` o `batch` (una acción de lote se decide por lote). `ActionsService.keep_all()` hace lo mismo con todas las visibles y devuelve cuántas. Ninguna de las dos llama a un conector, y no tocan preguntas ni propuestas.
- **Evento.** `ActionChange` lleva `sender`, `subject` y `mail_reason` (`change_of(record, status, reason)`), y el evento `action` los expone (`null` fuera de correo).

## Lotes de la limpieza de correo (fase 4, § 7)

- `ActionsRegistry.record_executed(call, response, ctx, *, batch_id=None)`: una escritura de un lote de la limpieza guarda `batch_id`. Esas acciones no se anuncian una a una en el bus (no inundan el panel); el panel de la limpieza muestra el lote entero.
- `ActionsRegistry.of_batch(batch_id)`: las acciones de un lote, en el orden en que corrieron.
- `ActionsService.undo_batch(action_ids)`: deshace varias acciones en lotes exactos de como mucho `MAX_GROUP_CALLS` (20) llamadas inversas, en orden, con `undo=True` (D-086). Un lote sin inversa completa no se deshace (`not_undoable`). Si un lote exacto falla, sus acciones pasan a `undo_failed` y se detiene; las anteriores quedan `undone`.

## Preguntas y propuestas de correo (fase 4, D-082, D-087)

- Tipo `question` (migración 8): `registry.ask(message_id, sender, subject, snippet)` crea una pregunta `pending` con las tres opciones. Responderla la hace `mail/answers.py`, que llama a `registry.answer(...)` (a `answered`, con `answer`), `registry.transition` (a `dismissed`) o `registry.annotate_pending` (sigue `pending` con el motivo de un intento fallido). La acción de la escritura que ejecuta la respuesta es una acción `done` aparte, con su inversa.
- Propuesta de regla: `registry.propose_rule(call_json, description)` crea una `proposed` pendiente sin caducidad. Su `call_json` es el cambio (`{"rule_change": ...}`), no una llamada: por eso `ActionsService` la despacha a `RuleChanges` (`mail/rule_proposals.py`) en vez de al cerebro. Una pregunta nunca se acepta, se rechaza ni se deshace como cambio: esas operaciones devuelven `invalid_state`.
- Estados nuevos: `answered` (pregunta respondida) y `dismissed` (pregunta cuyo mensaje ya no está, con `message_gone`). Transiciones nuevas en `ALLOWED_TRANSITIONS`: `pending → answered`, `pending → dismissed`.
- `ActionOut` (`GET /actions`) agrega `sender`, `subject`, `snippet`, `options` y `answer` (solo preguntas).

## Estados

Entradas: una escritura permitida nace `done` (hook); una propuesta nace `pending` (`propose`).

**Propuesta de borrado de un proyecto (plan § 7).** Tipo `proposed`, capacidad `todos_notion`, descripción con el nombre del proyecto y su número de TO-DOs ("Delete <proyecto> and its N TO-DOs"; "1 TO-DO" en singular). Su lote son llamadas `notion-delete-pages` con `user_confirmed: true`, de hasta 20 páginas cada una (el proyecto y todos sus TO-DOs, terminados incluidos). Al aceptar, cada llamada corre en exacto con sus argumentos idénticos; la inversa es un lote de `notion-restore-pages` con los IDs que confirma la respuesta del borrado (`notion_delete_inverse`), de a 20. Si una respuesta no tiene la forma confirmada, la llamada no tiene inversa y la propuesta queda aceptada pero `not_undoable`. Al rechazar no se borra nada.

```
done ──undo ok──────────▶ undone
done ──keep─────────────▶ kept             (D-091: ya no se deshace)
done ──undo falla───────▶ undo_failed
accepted ──undo ok──────▶ undone
accepted ──undo falla───▶ undo_failed
undo_failed ──undo ok───▶ undone
undo_failed ──undo falla▶ undo_failed      (reintento)

pending ──accept ok─────▶ accepted
pending ──accept falla──▶ failed
pending ──reject────────▶ rejected
pending ──vence o accept tardío▶ expired
```

Transiciones permitidas (`ALLOWED_TRANSITIONS`, cualquier otra se rechaza sin tocar la base):

| Desde | Hacia |
| --- | --- |
| `done` | `undone`, `undo_failed`, `kept` |
| `accepted` | `undone`, `undo_failed` |
| `undo_failed` | `undone`, `undo_failed` (reintentar) |
| `pending` | `accepted`, `rejected`, `expired`, `failed` |

Cada cambio es un compare-and-set (`UPDATE … WHERE id=? AND status=?`), así que una operación concurrente no puede pisar otra.

## Flujos

**Registro (hook).** Tras cada llamada permitida, `ToolGate` llama a `record_executed(call, response, ctx)`:
- Lecturas y herramientas de sistema o noticias: no se registran.
- `todo_set_status`, `todos_refresh`, `project_create` y `project_finish` (`QUEUED_LOCAL_TOOLS`): no se registran en el chat; solo agendan trabajo y el trabajo registra lo que escribe. (`todos_refresh` no escribe: pide una lectura que la orden espera, D-118.) El cambio se registra una sola vez, cuando la sincronización lo sube a Notion (`record_done`), con la inversa armada con los valores previos de la caché (plan § 6).
- `event_propose` (`QUEUED_LOCAL_TOOLS`, D-052): tampoco se registra en el chat. Su handler llama a `propose_calls` con la `create_event` exacta, y así la propuesta es la única acción que aparece. Al aceptar, la llamada corre en exact y su evento queda `accepted` con la inversa `delete_event` (el par cuenta como propio, D-072).
- Contexto `exact`: no crea acción nueva (la maneja el servicio); guarda la respuesta para calcular la inversa de una propuesta aceptada.
- Respuesta con error del conector (`isError: true` o un dict con `error`): no se registra.
- Escritura o borrado normal: `done`, con `call_json` canónico (`canonical_call_json`; un lote de varias llamadas, `canonical_calls_json`, es un arreglo JSON, y una sola llamada conserva la forma de objeto), `inverse_json` (o `None` si no es deshacible) y una descripción con el nombre cuando hay uno usable (F-03): "Created project <nombre>", "Added TO-DO <nombre>", "Finished project <nombre>", "Marked <nombre> as <estado>"; si no, la frase fija de `DESCRIPTIONS`. El nombre sale de la llamada que ejecuta o propone el backend, de la caché de TO-DOs o de la propuesta, nunca del texto del modelo; se colapsan los espacios y se corta a 80 caracteres. Nunca se loguea (D-050).
- Nunca lanza: un error interno se loguea con el nombre de la excepción, sin contenido.

**Deshacer (`undo`).** Exige estado `done`, `accepted` o `undo_failed`, y una inversa. Si no hay inversa: `not_undoable`, sin correr el cerebro ni cambiar el estado. Si la hay, corre la(s) inversa(s) en `exact` (`BrainRequest(context=EXACT, exact_calls=(...))`, una o varias llamadas). Éxito solo si el filtro permitió **cada** llamada exacta **y** el registro recibió su respuesta: `undone`. Si no: `undo_failed` con el motivo (la `rule` del filtro, `not_executed`, `partial` o `brain_error`). Tras un éxito, avisa al dueño de la acción con el callback `settled` (la app pide un Refresh de TO-DOs si la capacidad es `todos_notion`, D-057).

**Aceptar (`accept`).** Solo desde `pending`. Si `expires_at` ya pasó, pasa a `expired` sin ejecutar. Si no, corre las llamadas de la propuesta en `exact` como un lote. Éxito solo si ejecutó **todas** (cada una una vez, en cualquier orden): calcula la inversa de cada una (un lote por llamada se aplana en un solo lote), guarda `inverse_json` y pasa a `accepted`. Si alguna no tiene inversa, la acción no se puede deshacer. Si ejecutó parte: `failed` con `partial` (la parte que sí corrió no tiene inversa guardada: queda como known gap de la feature 5). Si ejecutó parte: `failed` con motivo `partial` y `undoable: true`; la inversa es el lote de las llamadas que sí corrieron, y el panel puede deshacerla (`undo` acepta `failed` solo con motivo `partial` y con inversa). Fallo: `failed` con el motivo.

**Rechazar y caducar.** `reject` pasa `pending` a `rejected`. `expire_stale()` pasa a `expired` todas las `pending` vencidas (reloj inyectado, sin `sleep`).

**Concurrencia.** Todas las operaciones del servicio van bajo un `asyncio.Lock`. Doble aceptación: la segunda devuelve `invalid_state` y no ejecuta.

## Publicación (D-050)

`publish` recibe un `ActionChange(action_id, action_type, status, capability, description, reason, sender, subject, mail_reason)` por cada cambio. Nunca incluye `call_json`, la inversa ni valores del input. `sender`, `subject` y `mail_reason` solo tienen valor en las acciones de correo (D-091): el evento `action` los expone como texto plano y nunca van a los logs.

- **Servicio:** cada transición (deshacer, aceptar, rechazar, caducar). Puede ser síncrono o `Awaitable`; si falla, se loguea y el cambio de estado ya está hecho.
- **Registro (`ActionsRegistry(..., publish=...)`, síncrono):** el alta de una acción `done` (hook `record_executed`) y el alta de una propuesta `pending` (`propose`). Es un callable síncrono opcional; sin él, el registro no publica. Si falla, el alta ya está hecha: se loguea el nombre de la excepción y nada más, y no se propaga al hook.
- En la API (`jarvis.api.app`), ambos usan el mismo publicador: convierte el cambio en un evento `action` y toma el `command_id` de la orden en curso (`current_command_id()`); fuera de una orden, `null`.

## Resultado de las operaciones

`ActionOutcome(ok, status, reason)`. El motivo de la última transición se guarda en `actions.reason` (migración 2) y `GET /actions` lo devuelve; una transición sin motivo lo deja en `null`. Motivos: `not_found`, `invalid_state`, `not_undoable`, `expired`, `state_changed`, `not_executed`, `brain_error`, `internal_error`, o la `rule` del filtro (`guard`, `profile`, `context`, `catalog`, `global_prohibition`, `internal_error`). Los errores del cerebro o del almacén nunca se propagan.

## Limitaciones conocidas

- El cerebro ejecuta antes de que el estado cambie. Si el almacén falla justo después de una ejecución correcta, la acción queda en su estado anterior (una propuesta podría volver a ejecutarse si se acepta de nuevo). Riesgo aceptado en la fase 1.
- Nombre de una edición: `describe.describe_calendar_update` arma "Renamed X to Y" o "Moved X to 11:00" con el título previo (de la foto) y los valores nuevos; nunca el texto de la descripción. Otras ediciones o un título desconocido dan la descripción genérica.
- `is_jarvis_event(calendar_id, event_id)` compara el par (D-072). "primary", la ausencia de `calendarId` y el id del principal son el mismo calendario, pero solo si el registro conoce ese id (`ActionsRegistry(principal=...)`, que `app.py` toma de `DatesService.principal_id()`). Sin él, un evento creado con el id resuelto no se borra con "primary" (falla cerrado). El principal lo aprende `DatesService` de la respuesta de una llamada a `primary` (ver `dates/README.md`, regla de claves del principal), así que no hace falta un Refresh previo. Son propias las acciones `done`, `accepted` y `undo_failed` (`_OWNING_STATUSES`): un deshacer fallido deja el evento en el calendario, y su reintento debe poder borrarlo.
- Errores de conector y `SdkBrain`: `SdkBrain` engancha solo `PostToolUse`. El SDK tiene además `PostToolUseFailure`, que no se engancha; por eso una llamada que falla no llega al registro, y el filtro de `record_executed` descarta igualmente cualquier respuesta con `isError: true` o `error`. La forma real de `tool_response` en errores de MCP no está capturada todavía: queda por confirmar en la fase 2 (como el resto de las formas de respuesta).

## Archivos clave

- `registry.py`: `ActionsRegistry`, `ALLOWED_TRANSITIONS`, `DESCRIPTIONS` (frases fijas por herramienta), `canonical_call_json`, `is_connector_error`.
- `describe.py`: `clip_name`, `named`, `describe_todo_status`, `describe_notion_write` (los nombres de las descripciones, F-03).
- `changes.py`: `ActionChange`.
- `service.py`: `ActionsService`, `ActionOutcome`.
- `mail_context.py`: `MailContext`, `mail_verb`, `clip_subject`, `sender_text`.
- Persistencia: `jarvis.store.repositories.ActionsRepository` (`transition`, `set_inverse`; `mail_reason` desde la migración 10).

## Cómo probar

Desde `backend/`:

```powershell
uv run pytest tests/test_mail_rule_proposals.py tests/test_mail_answers.py tests/test_store_questions.py
uv run pytest tests/test_actions_registry.py tests/test_actions_describe.py tests/test_actions_service.py tests/test_actions_publish.py tests/test_store.py
uv run pytest tests/test_actions_keep.py tests/test_actions_mail_context.py tests/test_mail_context.py tests/test_store_keep.py
```

Usan FakeBrain con cassettes escritas en `tmp_path`, el filtro real, SQLite en `tmp_path` y un reloj falso (`tests/support_actions.py`). Ninguna prueba toca conectores ni la cuenta.
