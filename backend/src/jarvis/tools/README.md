# jarvis.tools

Filtro de herramientas: para cada llamada que intente el cerebro, decide en código si se permite o se rechaza y por qué (D-037, D-041 a D-043, D-049). Es determinista y no llama a ningún conector.

## Capas de `ToolFilter.decide(call, context)`

La primera capa que rechaza gana; `Decision.rule` dice cuál fue.

| # | `rule` | Qué revisa |
| --- | --- | --- |
| 1 | `global_prohibition` | La herramienta está en `prohibitions.py`. Rechazo siempre. |
| 2 | `catalog` | No está en `catalog.py` (D-041). Rechazo. |
| 3 | `context` | `summary` (D-095): ninguna herramienta, ni conector, web, local ni `ToolSearch`; el redactor del resumen no tiene herramientas (`summary_run` tampoco pasa). `mail` (D-080): solo `mcp__jarvis__mail_classes` y `ToolSearch` con `select:` de esa herramienta; cualquier otra herramienta (conector, web o local) se rechaza aunque esté en la lista. `mail_rule_propose` no existe aún y no debe entrar en este contexto. `exact`: solo pasa una llamada de la lista autorizada, con nombre e input idénticos; `ToolSearch` pasa solo como `{"query": "select:<nombres>"}` (con `max_results` entero opcional, que el modelo agrega) con nombres de la lista, sin gastar cupo (D-061) (JSON canónico, D-049), y cada una **una sola vez** (`ExactBudget`, D-055). En el brain, el hook reemplaza el input del modelo por el autorizado del mismo nombre que tenga cupo (D-059; `ExactBudget.choose`), así que el filtro recibe siempre la llamada autorizada. Si pasa, gasta su cupo; después **sigue** a las capas 4 y 5. `news` (lote de noticias, D-042): el lote lleva su lista autorizada (contexto `NEWS`). Solo pasan las herramientas web y de sistema de la lista (`WebSearch`, `ToolSearch` y las locales de noticias); cualquier herramienta de conector se rechaza aunque esté en la lista, porque se procesa contenido web no confiable. Fuera de un lote, `news` solo deja pasar web y sistema (sin lista). `WebSearch`/`WebFetch` solo existen en `news`. |
| 4 | `guard` | Reglas condicionales (`guards.py`). Las de "rechazo siempre" aplican también en `exact`; las de "solo en exact" pasan ahí y rechazan fuera. |
| 5 | `profile` | Lecturas pasan. Escrituras y borrados: primero se extraen los destinos (si no se pueden, rechazo en ambos perfiles). En `staging`, todos deben estar en el sandbox (D-027, D-043). En `production`, la capacidad debe estar liberada (D-028); si es `todos_notion`, además cada destino debe ser `local` o estar dentro del árbol de `root_page_id` de production (D-064, `destination is outside the Jarvis page`). Las demás capacidades de production no cambian. Aplica también en `exact`: deshacer una acción pasa si sus destinos siguen en el sandbox (o en el árbol, en production) y la capacidad sigue liberada. | **Gmail en production (D-079):** con `mail` liberado, solo pasan `trash_message`, `untrash_message`, `update_message_labels` (quitar `UNREAD`; poner `UNREAD`, o poner `INBOX` como segunda llamada de una deshacer), y `label_message`/`unlabel_message` con etiquetas propias de las reglas; todo sobre un mensaje leído en la pasada de correo abierta (`mail_production.py`). Sin pasada abierta, todo se rechaza, salvo el deshacer de una acción (D-086): `ExactBudget(undo=True)` admite sus llamadas listadas (restaurar, `INBOX` como segundo paso, etiquetas propias), nunca `trash_message`. `create_label`, las escrituras de hilo, las etiquetas del sistema y de categoría se rechazan siempre.
| — | `allow` | Ninguna capa rechazó. |
| — | `internal_error` | Cualquier excepción inesperada. Siempre rechaza (nunca permite). |

`reason` es una frase fija en inglés y nunca contiene valores del input (D-050, D-051).

## Archivos clave

- `model.py`: tipos (`Capability`, `Kind`, `Context` (`chat`, `news`, `exact`, `mail`), `ToolCall`, `Target`, `Decision`, `FilterContext`), `ExactBudget` (cupos del lote exacto, D-055; `choose` elige la llamada autorizada que corre en lugar de la del modelo, D-059; `undo` marca el lote de deshacer, D-086) y `call_key` (JSON canónico de nombre e input).
- `names.py`: nombres completos de las herramientas que otros módulos referencian (D-033), incluidos `WEB_SEARCH`, las herramientas locales de noticias y las de correo (`MAIL_CLASSES`, `MAIL_READ`, `MAIL_TRIAGE`).
- `responses.py`: lectores tolerantes de las respuestas. Noticias (plan phase 3, § 1.3 bis; D-069): `web_search_results(response, limit=)` lee solo los `dict` de `results` y su `content` (`title`, `url`); descarta los `str` (resumen generado), las URL que no sean http(s) o no tengan host, los duplicados y los títulos vacíos; recorta el título a 200 caracteres y corta en `limit`. `None` si la forma no tiene `results` como lista. Calendario (plan phase 3, § 1.3): `calendar_list`, `calendar_events` (eventos normalizados, descarta cancelados y malformados, `nextPageToken`), `calendar_event` (create, get y update), `calendar_written_to` (calendario de una escritura), `canonical_calendar_id` ("primary", ausencia y el id del principal son el mismo, D-072), `learned_principal` (el principal que nombra la respuesta de una llamada dirigida a `primary`). Las fechas usan hora con desfase en la zona del principal.

**Regla de claves del principal (D-072).** `calendar_written_to` devuelve el `calendarId` de la llamada cuando es explícito y distinto de `primary`; si no, el `organizer.email` de la respuesta (cuando `organizer.self` es `true`), y si no, `primary`. `learned_principal` devuelve ese correo solo para una llamada dirigida a `primary`: es lo que `DatesService.learn_principal` guarda como principal. Fotos, caché y `is_jarvis_event` comparan con `canonical_calendar_id(id, principal)`, así que `primary`, la ausencia y el correo del principal son el mismo calendario una vez aprendido. Una llamada a otro calendario nunca aprende el principal.
- `prohibitions.py`: prohibiciones globales (D-037). `PROHIBITED_TOOL_NAMES` es la lista explícita de nombres completos para `disallowed_tools` (D-031). Los prefijos de conectores completos (Docs, Sheets, Drive, Claude Docs y `notion-calendar-`) se cubren solo por prefijo.
- `catalog.py`: `ToolSpec` y `CATALOG`, la tabla declarativa de herramientas.
- `targets.py`: normalización de IDs de Notion (32 hex en minúsculas; acepta `notion.so`, `app.notion.com/p/<id>?…` y `collection://<uuid>`), extractores de destino (ver "Formas de entrada de Notion") y extractores locales (`local_field`, `local_fixed`, destino `TargetKind` `local`). Fallan con `TargetError`.
- `guards.py`: reglas condicionales (etiquetas de sistema, invitados, borrados, skills, columnas, eventos propios: `delete_event` pide la propiedad del par (calendario, evento), D-072). `mail_inbox_guard`: `INBOX` se pone en un mensaje solo como segunda llamada de su deshacer en el mismo lote (D-085), en ambos perfiles. `calendar_update_guard` es la lista blanca de `update_event` (D-068): todo lo que no esté en la lista se rechaza, no solo lo prohibido.
- `inverses.py`: llamadas inversas para deshacer (D-049). Una inversa puede ser una llamada, un lote (`tuple`, que deshacer ejecuta junto, D-055) o `None` (no deshacible). `mail_trash_inverse` (D-085): la inversa de `trash_message` es `untrash_message` y, si la foto previa de la pasada tenía `INBOX`, también `update_message_labels` con `addLabelIds: ["INBOX"]`; sin foto (la pasada no leyó el mensaje) no hay inversa. La foto es `labelIds` de la primera lectura del mensaje en la pasada (`ToolSpec.pass_inverse`, `ActionsRegistry(previous_labels=)`). Sin ID en la respuesta, no hay inversa. El borrado de páginas (`notion-delete-pages`) se deshace con `notion-restore-pages` usando los ids que confirma la respuesta (`notion_delete_inverse`), y solo si todos fueron pedidos por la llamada. La inversa de crear un evento borra en `primary` cuando la llamada no nombró otro calendario (D-070: en production el id explícito del calendario propio se rechaza). La inversa de editar (`calendar_update_event_inverse`) es un `update_event` del mismo evento con los valores previos de los campos tocados, tomados de la foto anterior a la edición (D-068); con `startTime`, `endTime` o `allDay` restaura los tres; nunca borra ni toca una serie.
- `photos.py`: `EventPhoto` (los campos editables de un evento, normalizados como Fechas: horas con desfase en la zona del principal, día completo con fecha y fin exclusivo). `photo_from_response` (respuestas de `get_event`, `create_event`, `update_event`, en UTC), `photo_from_event` (entrada de la caché, sin descripción), `photo_to_json`/`photo_from_json`. `EventPhotoLookup` es el tipo del lookup que usan el filtro y el registro.
- `responses.py`: lectores tolerantes de respuestas. Devuelven `None` si no entienden la forma (falla cerrado). Los de Notion leen las formas reales capturadas (ver abajo). Correo (plan fase 4, § 1.3): `gmail_messages_read` (mensajes de `search_threads`, con los que no se leen contados como descartados), `gmail_messages`, `gmail_message` (`get_message`), `gmail_next_page`, `gmail_labels` (nombre a id, de `list_labels`), y `gmail_search_ids`. Un mensaje sin un campo requerido se descarta, no lanza excepción.
- `mail_production.py`: `production_mail_decision(call, mail_pass)` (D-079). Decide las escrituras de Gmail en production: solo las admitidas, sobre mensajes que la pasada de correo abierta observó, con las etiquetas propias de sus reglas. Todo lo demás se rechaza. Los motivos son frases fijas.
- `provenance.py`: `Provenance.is_sandbox(target)` (staging, D-043) y `Provenance.is_production_destination(target)` (production, D-064), y `Provenance.observe(call, response, context)`. Cada perfil tiene su raíz y su almacén: staging, la raíz de `sandbox.yaml` sobre `observed_resources`; production, el `root_page_id` de su `fuentes-notion` sobre `production_observed_resources` (`ProductionObservedResourcesRepository`, que falla cerrado: tabla ausente o ilegible = vacío). Un ID de un perfil nunca vale en el otro. Production observa solo herramientas de Notion; sin raíz válida, ningún ID de Notion pasa. Reglas de Notion en la sección siguiente. En production, mientras hay una pasada de correo abierta (`mail/passes.py`), las lecturas `search_threads` y `get_message` la llenan con los mensajes que devuelven, y `list_labels` resuelve sus etiquetas propias (D-079); fuera de una pasada no registran nada.
- `filter.py`: `ToolFilter`, que une las capas. En la capa 4, una edición (`update_event`) exige la foto del evento (`event_photo`), que no sea una serie y que tenga el valor previo de cada campo que cambia (D-068); sin foto, el motivo dice que hay que leer el evento con `get_event` primero. En la capa 5, con `calendar` liberado en production, solo cuenta el calendario principal (`calendarId` ausente o `primary`; un id de correo explícito se rechaza aunque sea el principal, D-070).

## Lectores de Notion y procedencia (fase 2, plan § 1.4)

Las formas de Notion son las capturadas en staging; los IDs de los fixtures son ficticios (`backend/tests/fixtures/notion/*.json`). Cada lector devuelve `None` (o una tupla vacía) ante cualquier forma inesperada; nunca lanza ni infiere IDs.

| Lector | Forma | Qué devuelve |
| --- | --- | --- |
| `notion_created_ids` | `notion-create-pages`: `{"pages": [{"id"}]}` | Ids de las páginas nuevas |
| `notion_database_created` | `notion-create-database`: `{"result": texto}` con `<database url>`, `<data-source url="collection://…">` y `<ancestor-path>` | Base, data source y ancestros. Base y data source tienen IDs distintos |
| `notion_ancestor_ids` | `ancestor-path` de un `notion-fetch` (o de create-database) | Ids de los ancestros, o `None` si no hay `ancestor-path` |
| `notion_fetched_page_id` | `notion-fetch` de página: `url` y `metadata.type == "page"` | Id de la página |
| `notion_fetched_database` | `notion-fetch` de base: `metadata.type == "database"`, `<database url>`, `<data-sources>` y `ancestor-path` | Id de la base e ids de sus `<data-source url="collection://…">` (solo los de `<data-sources>`; un `dataSourceUrl` dentro del schema JSON, como el de una relación, no cuenta) |
| `notion_query_rows` | `notion-query-data-sources` modo `rows`: `{"results": [...]}` | `NotionRow` con `id` (de `url`; las filas no traen `id`), valores escalares, fechas (`date:<Prop>:start`; una fecha vacía no es error) |
| `notion_relation_ids` | Propiedad relación como texto JSON (`"Project"`) | Ids; JSON inválido → tupla vacía, sin excepción |
| `notion_relation_or_none` | Igual, pero distingue relación vacía (`()`) de ilegible (`None`) | Lo usa Refresh de Projects para la relación con los TO-DOs (plan § 7) |
| `notion_view_id` | `notion-create-view`: `view://<uuid>` | Id de la vista (debe aparecer una sola vez) |
| `notion_updated_page_id`, `notion_restored_ids` | `notion-update-page` (`page_id`), `notion-restore-pages` (`results[].id`) | Ids |
| `notion_deleted_ids` | `notion-delete-pages` confirmado: `{"results": [{"id", "url", "title"}], "note"}` (forma capturada en staging) | Ids normalizados; la `url` debe nombrar la misma página. Cualquier otra forma: `None` (sin inversa). Lo usa `notion_delete_inverse` |

Las fórmulas (`formulaResult://…`) se ignoran en las filas.

Procedencia (`Provenance.observe`, solo en `staging`):
- `notion-create-pages`: registra sus páginas nuevas si el destino de entrada es del sandbox (la respuesta no trae `ancestor-path`).
- `notion-create-database`: registra la base y su data source solo si el `ancestor-path` contiene `notion_root`.
- `notion-fetch` de página: registra la página solo si el `ancestor-path` contiene `notion_root`.
- `notion-fetch` de base: si el `ancestor-path` contiene `notion_root`, registra la base y sus data sources (así las filas de `All TO-DOs` pasan a ser del sandbox). Un fetch de data source (`collection://`) no tiene `ancestor-path` y no registra nada. Un fetch de la página raíz no registra sus hijos desde el contenido.
- `notion-query-data-sources`: en modo `rows`, si el data source de `data.data_source_url` ya es del sandbox, registra las filas por su `url`. En modo `view` (D-060), la fuente es la base de la `view_url` (el id de su ruta, `notion_view_url_ids`): las filas se registran solo si esa base ya está observada dentro del sandbox. Modo `sql` o formas desconocidas: no registra nada.
- Respuesta malformada o sin `ancestor-path` → no registra nada.
- Un texto con más de un `<ancestor-path>` o más de un `<data-sources>` (por ejemplo, un título con tags inyectados) es ambiguo: falla cerrado y no registra nada.

Los tags del `ancestor-path` traen `url` (captura real), también autocerrados con `title`, como `<parent-page url="…" title="…"/>`. Si un tag no trae `url`, esa entrada no cuenta y la procedencia falla cerrado.

Herramienta local de correo (D-084, D-087): `mcp__jarvis__mail_rule_propose` (`list`, `sender`/`subject`, `label` solo en `labels`). Es una lectura de la capacidad `system`: solo registra una propuesta de regla y nunca escribe el archivo. El filtro la admite únicamente en el contexto `chat`; `mail`, `news` y `exact` la rechazan (`_check_context`), así que un correo no puede llegar a ella.

## Cómo agregar una herramienta

No se agrega sin plan o decisión previa (D-041): la herramienta, su capacidad, su tipo, cómo se extrae su destino y sus reglas tienen que estar en el plan de la fase y, si cambian reglas, en `DECISIONS.md`.

Luego:
1. Agregar la fila a `CATALOG` (o al bloque de lecturas) con su capacidad y tipo. Una escritura o un borrado necesita `targets`.
2. Si tiene reglas condicionales, escribir el guard en `guards.py`. Si su inversa es simple, usar `copy_inverse` en `inverses.py`.
3. Actualizar la tabla `EXPECTED` de `tests/test_tools_catalog.py`. El test falla si el catálogo y la tabla no coinciden.
4. Agregar el caso a la matriz de escrituras de `tests/test_tools_filter.py` si es una escritura.

Nunca agregar lógica `if nombre == ...` en `filter.py`: las reglas van en la tabla o en un guard.

## Prohibiciones (D-037)

- `permanent` (nunca se liberan): Gmail `send_message`, `reply`, `forward`, `create_draft`, `update_draft`, `delete_draft`.
- `v1`: Gmail `mark_message_spam`, `mark_thread_spam`, `delete_label`, `update_label`, `download_gmail_attachment`; Calendar `respond_to_event`; Notion de comentarios (`notion-create-comment`, `notion-update-comment`, `notion-delete-comment`, `notion-get-comments`, `notion-set-discussion-resolved`, `notion-set-comment-reaction`), memoria y skills (`notion-memory-search`, `notion-convert-page-to-skill`, `notion-download-skill`, `notion-upload-skill`, `notion-update-skill-settings`, `notion-get-enabled-skills`); prefijos `mcp__claude_ai_Google_Docs__`, `mcp__claude_ai_Google_Sheets__`, `mcp__claude_ai_Google_Drive__`, `mcp__claude_ai_Claude_Docs__`, y `notion-calendar-*`.

## Cómo probar

Desde `backend/`:

```powershell
uv run pytest tests/test_tools_calendar.py tests/test_tools_photos.py tests/test_tools_targets.py tests/test_tools_responses.py tests/test_tools_guards.py tests/test_tools_inverses.py tests/test_tools_prohibitions.py tests/test_tools_catalog.py tests/test_tools_provenance.py tests/test_tools_filter.py tests/test_tools_exact_batch.py tests/test_tools_local.py tests/test_tools_production_scope.py
uv run --with pytest-cov pytest --cov=jarvis.tools   # cobertura (evidencia, no gate)
```

Los tests usan dobles en memoria; `test_tools_provenance.py` también usa SQLite real con `tmp_path`. Ninguno toca conectores, `data/` ni `config/` reales. Los lectores de Notion se prueban con los fixtures de `backend/tests/fixtures/notion/`.

## Formas de entrada de Notion (fase 2, plan § 1.4)

Los extractores de destino leen las formas reales del conector (`backend/tests/test_tools_targets.py` las prueba con esas formas exactas):

| Herramienta | Destino |
| --- | --- |
| `notion-create-pages` | `parent` (`page_id`, `database_id`, `data_source_id`). Sin `parent`, con `"memory"`, con `teamspace_id` o con `creation_mode: "draft"` → `workspace` (fuera del sandbox). |
| `notion-create-database` | `parent.page_id`, o `workspace` si no hay padre. |
| `notion-create-view` | Exactamente uno de `database_id` o `parent_page_id`. `dashboard_view_id` o más de un contenedor → `TargetError` (rechazo). |
| `notion-update-page` | `page_id` (id o URL). |
| `notion-delete-pages`, `notion-restore-pages` | Cada id de `page_ids`. |
| `notion-query-data-sources` (lectura) | No es destino. `notion_query_source` da la fuente en `data.mode == "rows"` con un único `data.data_source_url`, o la base de `data.view_url` en `mode == "view"` (D-060); `sql` o cualquier otra forma dan `None`. |

Todas pueden traer `workspace`: el extractor lo ignora para el destino.

## Presupuesto del lote exacto (D-055)

- `ExactBudget(calls)` se crea por orden. Cada llamada de la lista es un cupo; dos idénticas son dos cupos. `has` mira, `consume` gasta.
- `ToolFilter.decide` **mira** el cupo en la capa 3 y lo **gasta** solo cuando la decisión final es `allow` (después de guards y perfil). Un rechazo posterior deja el cupo intacto.
- `choose(call)`: la llamada idéntica si tiene cupo; si no, la primera autorizada con el mismo nombre que tenga cupo, en orden de lista; si no, `None`. No gasta nada (D-059).
- Sin presupuesto en contexto `exact` → `context`. Un JSON que no se puede comparar nunca coincide (falla cerrado).

## Herramientas locales (D-056)

- Nombres `mcp__jarvis__<tool>` en `names.py` (`TODOS_LIST`, `TODO_SET_STATUS`, `TODOS_REFRESH`, `PROJECT_CREATE`, `PROJECT_FINISH`, `EVENT_PROPOSE`, `NEWS_READ`, `NEWS_REFRESH`, `LOCAL_TOOL_NAMES`).
- Noticias (plan phase 3, § 6 step 5): `news_read` y `news_refresh` son lecturas con capacidad `system`, no `news`: no buscan en la web ni tocan un conector, y así corren en chat (la capacidad `news` solo vale en el lote de noticias).
- `event_propose` (plan phase 3, § 5 paso 7; D-052): escritura de calendario con destino `calendarId` (o el principal) y el `calendar_proposal_guard`. No llama al conector: solo registra una propuesta del `create_event` exacto (`dates/proposals.py`). Por ser de calendario, en production sigue la liberación de `calendar` y el principal (D-028, D-070), y en staging el sandbox (D-043).
- `create_event` usa `calendar_create_guard`: una lista blanca de campos (`CREATE_EVENT_FIELDS`: `summary`, `startTime`, `endTime`, `allDay`, `timeZone`, `location`, `description`, `attendees`, `addGoogleMeetUrl`, `calendarId`, `notificationLevel`) y los invitados solo en contexto exact (`attendee_guard`, D-052). La propuesta acepta la misma lista menos `notificationLevel` (`PROPOSAL_FIELDS`: la invitación va con el valor por defecto del conector, plan § 1.3), exige un título, un intervalo que termina después de empezar (`parse_event_span`) y al menos un invitado bien formado. Sin invitados, la propuesta se rechaza y el evento se crea directo.
- En `CATALOG` con capacidad `todos_notion`: `todos_list` es lectura; `todos_refresh` también es lectura (pide una lectura de Notion que la orden espera, D-057 y D-118). `todo_set_status`, `project_create` y `project_finish` son escrituras con destino `local`. Pasan por las mismas capas (D-041).
- `Provenance.is_sandbox` considera dentro del sandbox todo destino `local` (en staging pasan). En production, la liberación de `todos_notion` decide (D-028).
- Un nombre `mcp__jarvis__*` que no esté en el catálogo se rechaza con `catalog`.

## Respuestas tal como llegan por el hook

El SDK entrega el resultado de una herramienta MCP como texto JSON, a veces dentro de una lista de bloques de texto o de un `CallToolResult`. `responses.normalize_tool_response` deshace esa envoltura una sola vez, en `ToolGate.post_tool_use`, antes de la procedencia, del colector del lote y de `on_executed` (así el registro de acciones también ve `isError`). Nunca lanza; una forma que no reconoce pasa sin cambios.

## Edición de eventos (fase 3, D-068, D-070)

`update_event` es una lista blanca (`UPDATE_ALLOWED_FIELDS` en `guards.py`): cualquier campo que no esté aquí se rechaza, en staging y en production, incluso en el lote exacto. Cada campo admitido y por qué:

| Campo | Por qué se admite |
| --- | --- |
| `summary` | Título: el cambio más común y el que nombra la acción ("Renamed X to Y"). |
| `startTime`, `endTime`, `allDay` | Horario y día completo. Van juntos: si cambia solo el inicio, el conector conserva la duración, y la inversa restaura los tres (D-068). |
| `location`, `description` | Texto del evento. Un valor vacío se restaura como `""`. La descripción solo se puede deshacer con una foto que la tenga (una lectura con `get_event`, no la caché). |
| `calendarId`, `eventId` | Destino. El `eventId` puede ser el de una instancia recurrente; nunca el de la serie (el filtro lo rechaza si la foto es de una serie). |
| `timeZone` | Inocuo: el conector lo acepta junto a horas sin desfase. Solo cuenta si acompaña a un cambio de horario. |
| `notificationLevel` | Inocuo: no agrega invitados ni invitaciones. Solo cuenta si acompaña a un cambio de texto o de horario. |

Rechazados en v1, aunque los admita el conector: `addGoogleMeetUrl`, `googleMeetUrl` (Meet solo al crear), `addedAttendees`, `addedAttendeeEmails`, `removedAttendeeEmails` (invitados: se rechazan; D-052 los llevaría a propuesta cuando haya una decisión), adjuntos, recordatorios, `recurrence` y cualquier campo desconocido.

**D-070 (production).** Con `calendar` liberado, una escritura de calendario (crear, editar, borrar) solo pasa si su destino es el principal: `calendarId` ausente o `"primary"`. Un id explícito se rechaza aunque sea el correo del usuario, porque `list_calendars` no marca el principal. Por eso la inversa de crear usa `primary` cuando la llamada no nombró calendario. En staging sigue D-043 (solo el calendario de `sandbox.yaml`).

## Resumen diario (fase 5, D-095, D-097)

- `Context.SUMMARY` es el contexto de la redacción del resumen: el modelo escribe el texto con Sonnet, sin herramientas. El filtro lo rechaza **antes** de cualquier otra capa, en los dos perfiles, para toda herramienta (conector, web, local o `ToolSearch`). Pruebas: `uv run pytest tests/test_tools_summary_context.py`.
- `mcp__jarvis__summary_run` (`SUMMARY_RUN`, `Capability.SYSTEM`, lectura): agenda el resumen después de la orden (`summary/handlers.py`). Pasa solo en chat y en los contextos de lectura, como las demás herramientas locales de sistema.
