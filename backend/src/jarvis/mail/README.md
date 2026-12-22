# jarvis.mail

Triage de correo (fase 4, D-079 a D-086). Clasifica el correo nuevo de Gmail en una **pasada**: lee la bandeja no leída, decide cada mensaje con las reglas de `reglas-correo.yaml` y, para lo que quedó abierto, con Haiku (solo metadatos), y ejecuta las escrituras en un lote exacto. Cada escritura queda como acción con su inversa (deshacer, D-049).

## Archivos clave

- `model.py`: `MailMessage` (inmutable, sin cuerpo): `id`, `thread_id`, `sender` (dirección), `sender_domain`, `display_name`, `subject`, `snippet` (máx. 300), `date`, `label_ids`; propiedades `unread`, `in_inbox` y `category` (la etiqueta `CATEGORY_*`). `is_system_label` dice si un nombre es de Gmail.
- `rules.py`: `evaluate(message, rules) -> RuleVerdict(klass, labels, matched)`. Puro. Precedencia de clase: `always_important` > `junk` > `informational_only` > `offers_of_interest` (informativo). Las `labels` son aparte de la clase. `matched` nombra reglas (`junk[0]`), nunca contenido.
- `plan.py`: decisión por mensaje, en código (D-081, D-084). `decide(...)` → `Decision(klass, source, labels, skipped)`; `planned_writes(decision, label_ids)` → las llamadas de Gmail (`trash_message`, `update_message_labels` con `removeLabelIds:["UNREAD"]`, `label_message`) y las etiquetas que Gmail no tiene.
- `classify.py`: lo que lee Haiku (D-080). `classify_text(messages)`: instrucción fija en inglés y un JSON por mensaje (`id`, remitente-dirección, asunto, fragmento, fecha, categoría), escapado; el cuerpo nunca va. `BatchClassifier`: acepta las clases de `mail_classes` solo para los ids del lote en curso (esquema cerrado).
- `passes.py`: la pasada de correo (D-079, ver abajo).
- `store.py`: estado en SQLite (migración 7): `mail_state` (una fila: marca, IDs vistos, conteos, `more`, etiquetas que faltan) y `mail_triage` (una fila por mensaje decidido: id, clase, origen `rule|model|fallback`, etiquetas aplicadas, estado `done|failed|unclassified`). No guarda remitente ni asunto: para mostrar un dudoso después se vuelve a leer por id (minimización).
- `service.py`: `MailTriageService`, la pasada completa (ver "Flujo").
- `handlers.py`: las herramientas locales `mail_read`, `mail_triage` y `mail_classes` (`mcp__jarvis__*`).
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

Resumen (`summary` de `mail_read`, en inglés): `Marked N as read, moved M to trash, labeled K; D doubtful.` Si quedan más: ` More unread mail is waiting for the next triage.` Sin contenido de correos.

## Contratos

- `GET /mail` y el evento `panel` con `panel: "mail"` (mismo cuerpo):
  `{"updated_at": str | null, "status": "none"|"done"|"failed"|"no_baseline", "counts": {"read", "trashed", "labeled", "doubtful", "important"}, "more": bool, "missing_labels": [str]}`.
- `POST /mail/triage` (202, `{"days"?: 1..60}`): encola la pasada. Production sin `mail` → `409 {"detail": {"code": "mail_not_released", ...}}`, sin llamar al cerebro.
- `mail_read` (local): el cuerpo de `GET /mail` más `summary`. Nunca lee Gmail.
- `mail_triage` (local, `{"days"?}`): agenda la pasada después de la orden (D-048). Error claro si el perfil no libera `mail`.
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
- **Cada orden del chat abre su pasada** mientras dura (`CommandQueue(order_scope=...)`, D-086), en staging y en production con `mail` liberado. Lo que la orden lee queda observado; una escritura sobre un mensaje no leído en esa orden se rechaza. La pasada se cierra aunque la orden falle.
- **Deshacer fuera de una pasada (D-086).** La inversa de una acción que Jarvis ejecutó corre en production sin pasada, solo como lote de deshacer (`ExactBudget(undo=True)`, `BrainRequest.undo`). Admite: `untrash_message`, `update_message_labels` (quitar o poner `UNREAD`, o `INBOX` como segundo paso de un deshacer de papelera, D-085) y las etiquetas propias. Nunca `trash_message`.
- **Staging** guarda la foto de `label:jarvis-test`, así una papelera del chat en el sandbox también se puede deshacer.

## Qué escribe production

Solo lo que `tools/mail_production.py` admite: `trash_message`, `untrash_message`, `update_message_labels` (quitar o poner `UNREAD`; poner `INBOX` como segundo paso de un deshacer) y `label_message`/`unlabel_message` con etiquetas propias de las reglas, todo sobre mensajes observados en la pasada abierta, o como inversa de un deshacer. `create_label`, las escrituras de hilo y las etiquetas de sistema o de categoría se rechazan.

## Límites conocidos

- Si 50 o más mensajes vistos y dudosos ocupan la primera página de Gmail, la pasada no avanza hasta que cambie la bandeja (no pide la página siguiente). Lo dice la pasada en el log como `more`, sin contenido.
- Los dudosos no tienen remitente ni asunto guardados: la feature 3 los vuelve a leer por id.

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
