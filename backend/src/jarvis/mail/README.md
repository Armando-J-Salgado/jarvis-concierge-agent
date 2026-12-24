# jarvis.mail

Triage de correo (fase 4, D-079 a D-086). Clasifica el correo nuevo de Gmail en una **pasada**: lee la bandeja no leída, decide cada mensaje con las reglas de `reglas-correo.yaml` y, para lo que quedó abierto, con Haiku (solo metadatos), y ejecuta las escrituras en un lote exacto. Cada escritura queda como acción con su inversa (deshacer, D-049).

## Archivos clave

- `model.py`: `MailMessage` (inmutable, sin cuerpo): `id`, `thread_id`, `sender` (dirección), `sender_domain`, `display_name`, `subject`, `snippet` (máx. 300), `date`, `label_ids`; propiedades `unread`, `in_inbox` y `category` (la etiqueta `CATEGORY_*`). `is_system_label` dice si un nombre es de Gmail.
- `rules.py`: `evaluate(message, rules) -> RuleVerdict(klass, labels, matched)`. Puro. Precedencia de clase: `always_important` > `junk` > `informational_only` > `offers_of_interest` (informativo). Las `labels` son aparte de la clase. `matched` nombra reglas (`junk[0]`), nunca contenido.
- `plan.py`: decisión por mensaje, en código (D-081, D-084). `decide(...)` → `Decision(klass, source, labels, skipped)`; `planned_writes(decision, label_ids)` → las llamadas de Gmail (`trash_message`, `update_message_labels` con `removeLabelIds:["UNREAD"]`, `label_message`) y las etiquetas que Gmail no tiene.
- `classify.py`: lo que lee Haiku (D-080). `classify_text(messages)`: instrucción fija en inglés y un JSON por mensaje (`id`, remitente-dirección, asunto, fragmento, fecha, categoría), escapado; el cuerpo nunca va. `BatchClassifier`: acepta las clases de `mail_classes` solo para los ids del lote en curso (esquema cerrado).
- `passes.py`: la pasada de correo (D-079, ver abajo). `MailPasses.message_of(id)` da la primera lectura de un mensaje (remitente, asunto y etiquetas) a las acciones del chat (D-091).
- `context.py`: el contexto de cada escritura de correo (D-091): `write_context(decision, write)` (triage, limpieza) y `answer_context(message, call, answer)` (respuesta a una duda). Ver "Contexto de las acciones".
- `store.py`: estado en SQLite (migración 7): `mail_state` (una fila: marca, IDs vistos, conteos, `more`, etiquetas que faltan) y `mail_triage` (una fila por mensaje decidido: id, clase, origen `rule|model|fallback`, etiquetas aplicadas, estado `done|failed|unclassified`). No guarda remitente ni asunto: para mostrar un dudoso después se vuelve a leer por id (minimización).
- `service.py`: `MailTriageService`, la pasada completa (ver "Flujo").
- `handlers.py`: las herramientas locales `mail_read`, `mail_triage` y `mail_classes` (`mcp__jarvis__*`).
- `cleanup.py` (`CleanupService`, limpieza inicial, D-088, D-089): simulacro, exclusiones, aprobación, ejecución por lotes y deshacer de un lote. Ver "Limpieza inicial por categoría".
- `cleanup_plan.py`: la decisión de un mensaje de la limpieza y su acción (pura): reglas, atajo por categoría (Promociones y Social), modelo para Actualizaciones y Principal.
- `cleanup_store.py` (`CleanupStore`): tablas `cleanup_runs`, `cleanup_messages` y `cleanup_batches` (migración 9).
- `answers.py` (`QuestionAnswers`, D-082, D-087): responder una pregunta. Ver "Preguntas y respuestas".
- `rule_proposals.py` (`RuleProposals`, D-087): propuestas de cambio a `reglas-correo.yaml`; aceptar, deshacer y rechazar; la herramienta local `mail_rule_propose` (`mail_rule_handlers`). Ver "Reglas propuestas".
- Lectores de Gmail: `tools/responses.py` (`gmail_messages_read`, `gmail_labels`, `gmail_next_page`, ...).

## Flujo de una pasada (`MailTriageService.refresh(days=None)`)

1. Sin `mail` liberado en el perfil (production antes de D-028): no lee nada.
2. Sin marca y sin `days`: guarda `no_baseline` y no lee (D-083). Con `days` y sin marca: consulta `newer_than:<days>d`. Con marca: `after:<marca>`.
3. Consulta: `in:inbox is:unread <clausula>`, y en staging además `label:jarvis-test` (D-043). Lote exacto de lectura: `search_threads` (`pageSize` 50) y `list_labels`. La pasada abierta se llena con esas lecturas (D-079).
4. Como máximo 50 mensajes por pasada, los no vistos (`seen`). Las reglas deciden lo que pueden; el resto va a Haiku en lotes de 25. Un lote que falla deja sus mensajes `unclassified` (dudosos) y no escribe nada de ese lote (D-080).
5. Todas las escrituras de la pasada van en **un** lote exacto (D-055). Cada una que corrió se registra como acción con su inversa (`ActionsRegistry.record_executed`).
6. Se guarda el resultado y el estado (solo al terminar la pasada). Un error guarda `failed`, deja la marca anterior y la pasada siempre se cierra.

Reglas de la decisión (D-081, D-084):
- una regla de clase gana; sin regla, la clase del modelo; sin clase, `doubtful`;
- `junk` va a la papelera solo con dos señales: una regla `junk` (sin etiquetas propias), o el modelo dice `junk` y Gmail lo tiene en `CATEGORY_PROMOTIONS`. Si no, `doubtful`. Spam no se ve, así que no es señal (D-086);
- un mensaje que coincide con una regla `labels` nunca va a la papelera;
- `informational` pierde `UNREAD` (si lo tenía); `important` y `doubtful` no se tocan;
- una etiqueta propia se agrega solo si el mensaje no la tiene (la inversa es exacta); si Gmail no tiene la etiqueta, queda en `missing_labels` y no se escribe.

La limpieza inicial (ver su sección) usa las mismas reglas de `evaluate` y `planned_writes`. El triage no procesa lo que la limpieza ya escribió o encontró desaparecido (`handled`, `CleanupStore.handled_ids`).

Resumen (`summary` de `mail_read`, en inglés): `Marked N as read, moved M to trash, labeled K; D doubtful.` Si quedan más: ` More unread mail is waiting for the next triage.` Sin contenido de correos.

## Contratos

- `GET /mail` y el evento `panel` con `panel: "mail"` (mismo cuerpo):
  `{"updated_at": str | null, "status": "none"|"done"|"failed"|"no_baseline", "counts": {"read", "trashed", "labeled", "doubtful", "important"}, "more": bool, "missing_labels": [str]}`.
- `POST /mail/triage` (202, `{"days"?: 1..60}`): encola la pasada. Production sin `mail` → `409 {"detail": {"code": "mail_not_released", ...}}`, sin llamar al cerebro.
- `mail_read` (local): el cuerpo de `GET /mail` más `summary`. Nunca lee Gmail.
- `mail_triage` (local, `{"days"?}`): pide a la orden que espere la pasada (D-118): corre después del primer turno, no es cancelable ni tiene tope (escribe en Gmail; la orden la espera hasta el final) y el segundo turno responde con el resultado; una pasada `failed` es una lectura fallida. Error claro si el perfil no libera `mail`, y entonces no hay segundo turno.
- `mail_classes` (local, solo en el contexto `mail`): `{"classes":[{"id","class"}]}` con `class` en `important|informational|junk|doubtful`. Responde `{"accepted", "ignored": {"unknown", "repeated", "invalid"}}`. No escribe nada en Gmail.

## Preguntas y respuestas (feature 3, D-082, D-087)

- Cada `doubtful` de una pasada (y que no tenga ya una pregunta `pending`) crea una acción `question` en `actions` con remitente, asunto y fragmento, solo para mostrarlos como texto plano. El triage nunca crea una regla por el contenido de un correo.
- `QuestionAnswers.answer(action_id, answer)` (`important | informational | junk`), desde la cola (`POST /actions/{id}/answer`):
  1. abre una pasada (si ya hay una abierta, la pregunta sigue `pending` con `pass_busy`);
  2. lee el mensaje con `get_message` en `METADATA_ONLY` en un lote exacto de lectura (ese lector observa el mensaje en la pasada, `responses.gmail_message_metadata`);
  3. si el mensaje ya no está (error del conector o respuesta vacía), la pregunta pasa a `dismissed` con `message_gone` y no escribe nada; si el cerebro no ejecutó la lectura, sigue `pending` con `read_failed`;
  4. escribe en otro lote exacto: `junk` → `trash_message`; `informational` → quita `UNREAD` solo si lo tiene; `important` no escribe;
  5. cada escritura que corrió se registra como acción `done` con su inversa (la papelera vuelve a `INBOX`, D-085); si alguna falló, la pregunta sigue `pending` con `write_failed`;
  6. la pregunta pasa a `answered` con su respuesta y se propone una regla por remitente: por dominio, o por dirección si el dominio es genérico (gmail.com, outlook.com…). No se propone si la regla ya existe.
- Responder dos veces es `invalid_state`; la pasada se cierra siempre.

## Reglas propuestas (D-087)

- Una propuesta es una acción `proposed` cuya llamada es el cambio: `{"rule_change": {"list", "rule"}}`. Su descripción es el cambio en inglés, por ejemplo `Add to junk: sender "@shop.example.net"`. Crear la propuesta no escribe nada.
- Aceptar: `RuleProposals.apply` llama a `config/rules_writer.apply_rule_change` (inserta, valida, reemplazo atómico), guarda la inversa (los bytes anteriores, en base64, y el hash de lo que Jarvis escribió) y recarga las reglas del servicio de triage (`MailTriageService.set_rules`). El siguiente triage aplica la regla sin el modelo.
- Deshacer: `restore_rule_file` devuelve los bytes exactos; si el archivo cambió desde entonces, falla con `file_changed` y no toca nada.
- Rechazar: solo cambia el estado.
- `mail_rule_propose` (herramienta local, solo en `chat`, D-084): `{"list": "always_important|informational_only|junk|labels", "sender"?, "subject"?, "label"?}`. Valida con el esquema, crea la propuesta y responde un texto corto. Nunca escribe el archivo.
- `actions/service.py` despacha la aceptación y el deshacer de una propuesta de regla al `RuleChanges` (`RuleProposals`); el cerebro no corre para ellas.

## La pasada de correo (D-079, D-086)

```python
passes = MailPasses()  # api/app.py, junto al registro y la procedencia
mail_pass = passes.open(rule_label_names)  # una sola abierta; open lanza PassAlreadyOpenError
mail_pass.observe(messages)  # las lecturas de la pasada (también las hace la procedencia)
mail_pass.resolve_labels(gmail_labels(response))  # nombre -> id, solo las etiquetas de las reglas
passes.close()  # siempre; una pasada cerrada no registra ni escribe
```

- **Primera lectura gana.** Un mensaje guarda los `labelIds` de su primera lectura: es la foto de la inversa de una papelera (D-085).
- **Cada turno de una orden del chat abre su pasada** mientras dura (`CommandQueue(order_scope=...)`, D-086; con D-118 cada turno tiene la suya, y la pasada del triage se abre fuera de ellas), en staging y en production con `mail` liberado. Lo que la orden lee queda observado; una escritura sobre un mensaje no leído en esa orden se rechaza. La pasada se cierra aunque la orden falle.
- **Deshacer fuera de una pasada (D-086).** La inversa de una acción que Jarvis ejecutó corre en production sin pasada, solo como lote de deshacer (`ExactBudget(undo=True)`, `BrainRequest.undo`). Admite: `untrash_message`, `update_message_labels` (quitar o poner `UNREAD`, o `INBOX` como segundo paso de un deshacer de papelera, D-085) y las etiquetas propias. Nunca `trash_message`.
- **Staging** guarda la foto de `label:jarvis-test`, así una papelera del chat en el sandbox también se puede deshacer.

## Qué escribe production

Solo lo que `tools/mail_production.py` admite: `trash_message`, `untrash_message`, `update_message_labels` (quitar o poner `UNREAD`; poner `INBOX` como segundo paso de un deshacer) y `label_message`/`unlabel_message` con etiquetas propias de las reglas, todo sobre mensajes observados en la pasada abierta, o como inversa de un deshacer. `create_label`, las escrituras de hilo y las etiquetas de sistema o de categoría se rechazan.

## Límites conocidos

- Si 50 o más mensajes vistos y dudosos ocupan la primera página de Gmail, la pasada no avanza hasta que cambie la bandeja (no pide la página siguiente). Lo dice la pasada en el log como `more`, sin contenido.
- Los dudosos no tienen remitente ni asunto guardados: la feature 3 los vuelve a leer por id.

## Limpieza inicial por categoría (fase 4, feature 4, D-088, D-089)

Limpia el rezago de no leídos de la bandeja, una categoría de Gmail a la vez (Promociones, Social, Actualizaciones y Principal). Consulta `in:inbox is:unread category:<c>` (en staging, además `label:jarvis-test`).

**Estados de una tanda** (`GET /mail/cleanup`, `runs[].status`): `none` (sin tanda), `simulating`, `simulated`, `paused` (con `phase` `simulate` o `execute` y `pause_reason`: `quota`, `page_error` o `restart`), `approved`, `executing`, `executed` y `failed` (`pause_reason` = `error`). Un `paused` o `failed` se reanuda con el mismo endpoint que lo empezó, desde su cursor (`pageToken`).

**Simulacro** (`POST /mail/cleanup/simulate`, 202): lee páginas de 50 con `search_threads` y `list_labels` en un lote exacto de lectura. Por mensaje, en este orden: las reglas (`always_important` y `labels` nunca van a la papelera); el atajo de D-089 (Promociones: `junk` a la papelera; Social: `informational`, leído); y para Actualizaciones y Principal, el modelo (lotes de 25, con la regla de dos señales de D-081). Un mensaje con una pregunta pendiente queda sin acción y no crea pregunta; un `doubtful` sin etiqueta queda con acción `none`. Se guarda cada decisión (id, categoría, clase, origen `rule|category|model|fallback`, etiquetas que cumple, acción planeada `trash|read|label|none`, remitente y asunto recortados solo para mostrar). **No escribe en Gmail** y funciona en production sin `mail` liberado. Antes de cada lote del modelo mira la cuota: sobre el 90 % (el mayor de las ventanas de 5 h y 7 días, de la última cuota del bus) pausa con `quota`. Al reanudar, lo ya decidido no vuelve a pasar por el modelo.

**Vista y decisiones:**
- `GET /mail/cleanup`: `{updated_at, writes_allowed, runs: [{category, status, phase, pause_reason, counts (por acción, sin excluidos), excluded, approved, results {done, gone, failed}, batches [{batch_id, status, changes, created_at}]}]}`.
- `GET /mail/cleanup/{category}/messages?action=&offset=&limit=`: `{total, offset, limit, items: [{id, sender, subject, action, labels, excluded, result}]}`.
- `POST /mail/cleanup/{category}/exclude` `{ids, excluded}`: solo con la tanda `simulated`.
- `POST /mail/cleanup/{category}/approve`: solo con `simulated`; congela los conteos que el usuario ve (`approved`).

**Ejecución** (`POST /mail/cleanup/{category}/execute`, 202): solo con la tanda `approved` (o `paused`/`failed` en la ejecución). En production exige `mail` liberado (D-028): si no, `409 mail_not_released` sin ninguna llamada. Dentro de una pasada de correo (D-079) vuelve a recorrer la consulta página a página; cada página observa sus mensajes, y solo se escribe sobre los aprobados y no excluidos que siguen sin leer y en la bandeja. Un aprobado que ya no aparece en la consulta queda `gone` al terminar. Las escrituras van en lotes exactos de como mucho 20, con las mismas llamadas e inversas que el triage (papelera: `untrash` y `INBOX`, D-085). Antes de cada lote mira la cuota (pausa `quota`). Si una página no se lee, la tanda queda `paused` con `page_error` y se reintenta. Un escrito que no corrió queda `failed` y no se repite. Al arrancar el servidor, una tanda `simulating` o `executing` queda `paused` con `restart`.

**Deshacer un lote** (`POST /mail/cleanup/batches/{batch_id}/undo`, 202): deshace todas las acciones del lote con `ActionsService.undo_batch` (lotes exactos de como mucho 20 llamadas inversas, D-086). El lote queda `undone` o `undo_failed`.

**Acciones:** cada escritura de un lote queda como acción con su `batch_id`. `GET /actions` **las excluye** (decisión de la fase 4, § 7): una tanda de 3 000 mensajes llenaría el panel de Acciones. Se ven y se deshacen por lote en `GET /mail/cleanup`. El bus no anuncia cada acción de un lote.

**Evento `panel` con `panel: "mail_cleanup"`:** el mismo cuerpo de `GET /mail/cleanup`, en cada cambio de estado, de página y de lote (como mucho uno por página o por lote).

**Nada de esto va a los logs:** solo categoría, conteos y códigos (D-050).

### Cómo probar la limpieza

Desde `backend/` (FakeBrain y el filtro real; nunca Gmail):

```powershell
uv run pytest tests/test_mail_cleanup_store.py tests/test_mail_cleanup_decide.py tests/test_mail_cleanup_service.py tests/test_mail_cleanup_triage_skip.py tests/test_actions_cleanup_batches.py tests/test_api_mail_cleanup.py
uv run pytest -m integration tests/integration/test_mail_cleanup_e2e.py
```

## Contexto de las acciones (D-091)

Cada escritura de correo que corre (triage, limpieza y respuestas) se registra con su contexto: el verbo (`Moved to trash`, `Marked as read`, `Labeled <etiqueta>`), el remitente y el asunto de su mensaje leído en la pasada, y el motivo de la decisión:

| Caso | Motivo (`mail_reason`) |
| --- | --- |
| Papelera por una regla `junk` | `junk rule` |
| Papelera por el atajo de Promociones (D-089) o por la segunda señal (D-081) | `Promotions` (la categoría de Gmail) |
| Leído de Social en la limpieza (D-089) | `Social` |
| Leído o importante por el modelo | `informational` o `important` |
| Etiqueta propia | `label rule` |
| Respuesta a una duda | `answered: important`, `answered: informational` o `answered: junk` |

El remitente y el asunto salen de la lectura de la misma pasada, nunca del modelo. Lo que queda en la base local y se muestra como texto plano; nunca va a los logs.

## Cómo probar

Desde `backend/`:

```powershell
uv run pytest tests/test_mail_questions.py tests/test_mail_answers.py tests/test_mail_rule_proposals.py tests/test_mail_metadata_read.py tests/test_tools_mail_rule_propose.py tests/test_config_rules_writer.py tests/test_api_questions.py
uv run pytest tests/test_mail_responses.py tests/test_mail_rules.py tests/test_mail_passes.py
uv run pytest tests/test_mail_observation.py tests/test_mail_production.py tests/test_mail_injection.py tests/test_mail_undo.py tests/test_mail_undo_outside_pass.py
uv run pytest tests/test_mail_service.py tests/test_mail_plan.py tests/test_mail_classify.py tests/test_mail_handlers.py tests/test_mail_order_pass.py tests/test_api_mail.py tests/test_tools_mail_context.py
uv run pytest -m integration tests/integration/test_mail_triage_e2e.py
```

Las pruebas corren contra el FakeBrain y el filtro real, nunca contra Gmail (D-012). La de punta a punta usa la captura `tests/fixtures/gmail/search_threads.json` con un mensaje con instrucciones maliciosas: no hay escrituras no autorizadas, las reglas no cambian y el resto del lote queda bien.

## Correo importante e informativo guardado para el resumen (fase 5, D-096)

- `seen.py` (`SeenStore`): en cada pasada, el triage guarda en `mail_seen` (migración 11) remitente (nombre o dirección), asunto (máx. 200), fragmento (máx. 300) y fecha, solo de los correos `important` e `informational`. Nada más: no hay cuerpo ni otras clases. Nada de eso va a los logs.
- `important_since(desde)`: los importantes guardados desde esa fecha que Jarvis no marcó leídos. `informational_since(desde)`: los informativos desde esa fecha, incluidos los que Jarvis marcó leídos, porque la lista muestra lo que leyó por el usuario. El resumen usa "importantes de hoy" = `important_since(ahora - 24 h)`.
- `read_at`: el triage lo marca cuando su propia escritura marca el correo leído (la pasada, en `service.py`). Límite conocido (D-096): un correo que el usuario lee directamente en Gmail sigue en la lista hasta que una pasada lo vea ya leído, y las pasadas solo leen no leídos.
- Pruebas: `uv run pytest tests/test_mail_seen.py tests/test_mail_service.py`.
