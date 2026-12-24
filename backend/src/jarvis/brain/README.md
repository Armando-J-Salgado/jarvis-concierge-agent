# jarvis.brain

El cerebro: el componente intercambiable que procesa una orden. Dos implementaciones del mismo protocolo: `FakeBrain` (cassettes YAML, para pruebas y desarrollo) y `SdkBrain` (Claude Agent SDK con la cuenta personal, D-029). Ambas pasan cada herramienta por el mismo `ToolFilter` y registran la procedencia igual (`hooks.py`).

## Contrato (`base.py`)

- `BrainRequest(text, context=Context.CHAT, exact_calls=(), model="sonnet", undo=False)`. Con `context=EXACT` o `context=NEWS` exige al menos una llamada en `exact_calls` (si no, `ValueError`); `exact_calls` solo se admite en esos dos contextos (`BATCH_CONTEXTS`). `NEWS` es el lote de noticias (D-042, D-069): su texto es `news batch`. `undo=True` solo con `EXACT`: el lote es la inversa de una acción (D-086, lo fija `ActionsService`). `MAIL` es la clasificación de correo (D-080): sin llamadas, `model="haiku"`, y su texto es la instrucción completa; solo pasa `mail_classes`.
- Eventos (`BrainEvent`, dataclasses inmutables):
  - `Status(state)`: `thinking` al empezar, `acting` antes de cada decisión de herramienta.
  - `Text(delta)`: texto del asistente.
  - `ToolUse(name, allowed, reason, rule)`: decisión del filtro. Nunca lleva los argumentos (D-050).
  - `Quota(info: QuotaInfo)`: uso de las ventanas de 5 h y 7 días, en porcentaje.
  - `Done(session_id)`: fin del turno.
  - `Error(kind, message)`: el turno termina con él. Los `kind` son fijos: `no_cassette`, `bad_cassette`, `internal_error` (fake); `brain_unavailable`, `brain_restarted`, `exact_failed`, `sdk_error`, `post_tool_failed`, y los `simulated` o los que defina un cassette (fake).
- `Brain` (Protocol): `run(request) -> AsyncIterator[BrainEvent]`, `reset_session()`, `aclose()`.
- `ExactBatchBrain` (Protocol, hereda de `Brain`): además `run_exact(calls, *, timeout=DEFAULT_EXACT_TIMEOUT, context=Context.EXACT) -> list[ExactResult]`. Con `context=Context.NEWS` corre el lote de noticias (solo web y sistema; la lista de `exact_batch_request(calls, context)`). Lo implementan `SdkBrain` y `FakeBrain`; quien llama tipa contra `ExactBatchBrain`.

Un `reason` es una frase fija en inglés; el `rule` dice qué capa decidió (ver `tools/README.md`).

## Lote exacto (D-055)

`await brain.run_exact(calls)` corre la lista de llamadas en un solo turno de **Haiku** y devuelve un `ExactResult(call, status, response)` por cada llamada, **en el orden del lote**:

- `status="executed"` con la respuesta que dio `PostToolUse` (las lecturas incluidas). `response` nunca se loguea.
- `status="not_executed"` si la llamada no llegó (no la pidió el modelo, la rechazó el filtro o el turno no terminó).
- `status="failed"` si el filtro la permitió pero el conector la rechazó: el hook `PostToolUseFailure` lo registra (D-060). Ese estado **no se reintenta**: un reintento gastaría otra vez el cupo compartido del conector. Se loguea solo el nombre de la herramienta y `failed`; el texto del error no se lee ni se loguea (D-050).
- Dos llamadas idénticas en el lote son dos cupos: la segunda pasa solo si el lote la lista dos veces.
- Cada llamada autorizada pasa **una sola vez** (`ExactBudget` en `tools/model.py`, creado por orden). El cupo se gasta solo si la decisión final es `allow`; una prohibición, un guard o el perfil que la rechazan no lo gastan.
- `run_exact` nunca lanza. Un error, un cliente que no arranca o un turno que excede `timeout` (segundos, por defecto `DEFAULT_EXACT_TIMEOUT` = 60) dejan sus llamadas como `not_executed`. Se loguea solo el motivo (`timeout` o el nombre de la excepción).
- Lo usan `ExactCollector` y `drain_exact` de `hooks.py`: el colector recibe `(call, response)` de cada `PostToolUse` y lo acomoda en su ranura.
- **Cuota en los lotes (D-010, fase 4):** cada `Quota` del turno de un lote exacto se entrega al callback `on_quota(QuotaInfo)` que `SdkBrain` y `FakeBrain` reciben al construirse (`drain_exact(..., on_quota=...)`). `api/app.py` lo conecta al bus con `quota_event` (el mismo evento que una orden del chat), así que `bus.last_quota` y la barra de cuota están al día durante un simulacro o una ejecución larga de correo, y la pausa al 90 % ve la cuota actual. Sin `on_quota` el lote no publica nada.
- **Lo autorizado se ejecuta, no lo del modelo (D-059).** El modelo elige la herramienta; los argumentos que corren y pasan las capas 4 y 5 son siempre los autorizados. `ExactBudget.choose` toma la llamada autorizada: la idéntica si tiene cupo; si no, la primera de la lista con el mismo nombre que aún tenga cupo; si no hay ninguna, la llamada queda sin reemplazo y la capa `context` la rechaza. En `sdk.py`, el `PreToolUse` devuelve `updatedInput` con el input autorizado solo en `EXACT` (en chat nunca se reescribe) y guarda la elección por `tool_use_id`, para que el `PostToolUse` registre la llamada autorizada. `ToolGate.decide` hace la elección en ambos brains. Los logs no llevan argumentos (D-050).
- `run_missing_once_more` (`base.py`) reintenta **una vez**, en un lote nuevo, solo las llamadas que quedaron `not_executed` (nunca las `failed`); el resultado final sale en el orden original del lote.
- La instrucción del modelo (`sdk.py`, `_exact_instruction`) está fija en inglés, enumera las llamadas en orden con sus argumentos JSON y pide no envolverlos en una clave ni en un string (D-059). El cliente es efímero, como antes; no toca el hilo de la conversación. `run` con `EXACT` (una sola llamada o un lote) sigue por la misma vía.

## Herramientas locales (D-056)

`local_tools.py` registra el servidor MCP en proceso `jarvis` del SDK. El modelo las ve como `mcp__jarvis__<tool>`:

| Herramienta | Capacidad | Destino (filtro) |
| --- | --- | --- |
| `todos_list` | lectura | — |
| `todo_set_status` (`todo_id`, `status`) | escritura local | `local:<todo_id>` |
| `todos_refresh` | lectura (la orden espera el Refresh, D-118) | — |
| `project_create` (`name`) | escritura local | `local:projects` |
| `project_finish` (`project_id`) | escritura local | `local:<project_id>` |
| `event_propose` (los campos de `create_event`, `attendees` obligatorio) | escritura de calendario (propuesta) | `calendar` (`calendarId` o principal) |

- Todas van en `CATALOG` con capacidad `todos_notion`, así que pasan por las mismas capas que cualquier herramienta (D-041). En staging son del sandbox; en production siguen la liberación de `todos_notion` (D-028).
- Los handlers son **inyectables**: `SdkBrain(..., local_handlers=...)` (un mapa nombre corto → `async` handler). Sin ellos, `stub_handlers()` responde un stub fijo. La aplicación inyecta los de TO-DOs (`jarvis.todos.handlers.todo_handlers`: `todos_list`, `todo_set_status`, `todos_refresh`) y los de proyectos (`jarvis.todos.handlers.project_handlers`: `project_create`, `project_finish`, que solo agendan el trabajo; plan § 7) y los de eventos (`jarvis.dates.proposals.event_handlers`: `event_propose`, que registra una propuesta y no crea nada; D-052).
- Un handler que lanza se convierte en un resultado de error para el modelo; el log lleva solo el nombre de la excepción.
- El servidor se crea una vez por cliente (`build_jarvis_server`), nunca se comparte entre clientes.
- `todo_set_status` acepta `status` solo como `pending`, `in_progress` o `finished` (enum en el esquema).

## FakeBrain: lotes y herramientas locales

- `run_exact(calls)` sin cassette propio emite cada llamada como paso `tool`. La respuesta sale de `exact.yaml`: `responses:` (mapa nombre de herramienta → respuesta) y, para el resto, `response:`.
- Con un cassette que coincide con el texto (`exact batch` para `run_exact`), se usan sus pasos; una llamada del lote que el cassette no lista queda `not_executed` (y se reintenta una vez), y un paso con el nombre de una autorizada pero otros argumentos ejecuta la autorizada en su lugar (D-059). Un nombre fuera de la lista se rechaza con `rule="context"`.
- Las herramientas locales también van en cassettes como cualquier `tool` (`name: "mcp__jarvis__todos_list"`).
- Un paso `tool` de herramienta local **sin** `response` ejecuta el handler inyectado (`FakeBrain(..., local_handlers=...)`) con la entrada permitida, como lo haría el SDK; así una propuesta se registra de verdad. Con `response`, el paso no ejecuta nada. Sin handler inyectado, no se ejecuta nada.

## Archivos clave

- `base.py`: contrato, eventos, `QuotaInfo`.
- `hooks.py`: `ToolGate` con `pre_tool_use(call, ctx) -> Decision` (filtro + `log_tool_event`) y `post_tool_use(call, response, ctx)` (procedencia y el callback `on_executed`, que recibe cada llamada permitida con su respuesta; el registro de acciones lo usa).
  La respuesta se normaliza una vez (`normalize_tool_response`, ver `tools/README.md`) antes de llegar a cada consumidor.
- `fake.py`: `FakeBrain(cassette_dir, tool_filter, provenance, *, on_executed=None)`. Emite sus eventos de forma perezosa, como el cerebro real: un `ToolUse` llega al consumidor antes de que corra el `on_executed` de esa herramienta (`action done`). Una excepción deja los eventos ya emitidos y termina en `internal_error`.
- `fake.py`: el lote de noticias (`news batch`) se responde con un cassette cuyo `match` es `news batch`: sus pasos `tool` de `WebSearch` contestan en orden, una por tema (el filtro asigna cada paso a la búsqueda autorizada de su mismo nombre). Sin cassette, cuenta el `exact.yaml`.
- `fake.py`: en el lote exacto, `responses` del `exact.yaml` admite claves `tool|calendario|página` y `tool|calendario` además de `tool` (Refresh de Fechas, por calendario y por página).
- `sdk.py`: `SdkBrain(settings, tool_filter, provenance, profile_config, *, client_factory, clock, on_executed=None)`. Opciones del SDK, hooks, `can_use_tool` (red de seguridad), traducción de mensajes y ejecución de órdenes EXACT. `on_executed` va al `ToolGate` igual que en `FakeBrain`: una escritura permitida llega al callback con su respuesta (la feature 5 lo conecta con `ActionsRegistry.record_executed`).
- `session.py`: `SdkSession`, el cliente vivo y su reinicio por inactividad (D-039). Recibe el reloj por inyección.
- `local_tools.py`: servidor MCP en proceso `jarvis` (D-056): esquemas fijos, handlers inyectables y stubs (ver "Herramientas locales").
- `quota.py`: `quota_from_raw(raw)`, normaliza `rate_limit_info.raw.unifiedWindows` (D-032) a porcentaje. Nunca lanza.

### Decisiones de diseño del SDK

- Opciones (D-030, D-031, D-042, D-047): `setting_sources=[]`, `plugins=[local: backend/runtime/plugin]`, `cwd=backend/runtime`, `env={"CLAUDE_CONFIG_DIR": ...}` (nunca `ANTHROPIC_API_KEY`), `tools=["ToolSearch", "Skill", "WebSearch", "WebFetch"]` (la opción `tools` existe en la versión fijada, 0.2.193), `disallowed_tools=PROHIBITED_TOOL_NAMES`, system prompt `claude_code` con `append` = `runtime/SYSTEM.md` más una línea con el perfil.
- En exacto, la instrucción pide cargar con `ToolSearch` (`select:` y el nombre exacto) las herramientas del lote que no estén disponibles, y prohíbe `Skill` y cualquier otra herramienta (D-061).
- El `PreToolUse` devuelve siempre `allow` o `deny` con el `reason` del filtro. Si una llamada llega a `can_use_tool`, se niega con `rule="safety_net"`.
- Los hooks corren dentro del lector del SDK; reportan a la orden en curso por una cola. La orden se procesa en una tarea aparte que lee el cliente.
- Una orden a la vez: un `asyncio.Lock` serializa `run` (D-048).
- Las órdenes EXACT usan un cliente efímero con su propio canal y su instrucción fija en inglés (`Call these tools, each exactly once and in this order. Pass each JSON object as the tool's arguments...`). No tocan el hilo de la conversación.
- Si el cliente lanza una excepción durante una orden, se emite `Error(kind="brain_restarted")`, se cierra y el siguiente `run` abre uno nuevo.

## Cassettes de `FakeBrain`

Cada `*.yaml` de la carpeta es un turno (ejemplos en `tests/fixtures/brain/`):

```yaml
match: "agenda de mañana"        # texto exacto, o:  match: {regex: "^lista .*"}
profile: staging                 # opcional; staging por defecto
steps:
  - tool:
      name: "mcp__claude_ai_Google_Calendar__list_events"
      input: {calendarId: "primary"}
      response: {items: []}      # respuesta que el conector devolvería
  - text: "No tienes eventos mañana."
  - quota: {five_hour_pct: 16.0, seven_day_pct: 4.0, five_hour_resets_at: 1797221400, seven_day_resets_at: 1797642000}
  - error: {kind: "simulated", message: "fallo simulado"}   # termina el turno
```

- Cada paso tiene exactamente una clave (`text`, `tool`, `quota` o `error`). Una clave de más o un tipo incorrecto hace un `Error(kind="bad_cassette")` que nombra el archivo.
- Un paso `tool` pasa por `ToolGate`. Si se permite, se registra la procedencia; si se rechaza, no hay post (no se ejecuta nada).
- Una orden EXACT sin cassette propio emite cada llamada autorizada como paso `tool`. Su respuesta sale de `exact.yaml` (`responses:` por nombre y `response:` para el resto; `profile:` también). Ese archivo no es un turno. Una orden EXACT con cassette propio usa los pasos de ese cassette: un paso con el nombre de una autorizada ejecuta la autorizada (D-059); un nombre fuera de la lista se rechaza con `rule="context"`.
- Sin cassette que coincida (y sin ser EXACT): `Error(kind="no_cassette")`.

## Cómo probar

Desde `backend/` (PowerShell):

```powershell
uv run pytest tests/test_brain_base.py tests/test_brain_quota.py tests/test_brain_hooks.py   # contrato, cuota, adaptadores
uv run pytest tests/test_api_quota_exact.py   # la cuota de un lote exacto llega a bus.last_quota
uv run pytest tests/test_brain_fake.py                                                       # FakeBrain con cassettes
uv run pytest tests/test_brain_session.py tests/test_brain_sdk.py                            # sesión y SdkBrain con cliente simulado (incluye on_executed)
uv run pytest tests/test_brain_local_tools.py tests/test_tools_exact_batch.py tests/test_tools_local.py   # lote exacto, herramientas locales y su servidor
```

Las pruebas nunca usan la cuenta ni conectores: `tests/support_sdk.py` trae un `ScriptedClient` que reproduce mensajes y llama a los hooks como lo haría la CLI. Los archivos de apoyo son `tests/support_brain.py` (filtro real con almacén en memoria) y `tests/support_sdk.py`.

## Smoke manual (no corre en CI)

Primera prueba real del cerebro, con la cuenta personal (`CLAUDE_CONFIG_DIR`, sin API key). Desde `backend/`:

```powershell
uv run python scripts/brain_smoke.py
```

Envía dos órdenes en staging con config vacía: una lectura de calendario y un intento de enviar correo. Imprime solo tipos de evento, nombres de herramienta, `allowed`, `rule` y la cuota. Nunca imprime texto de respuestas ni contenido. Su base y su log van a una carpeta temporal (`jarvis-smoke-*` en `%TEMP%`) que el script no borra; el log solo contiene identificadores y decisiones (D-050).

Si el envío se permitiera, es un bloqueo crítico: no seguir y reportarlo.

El lote exacto de la fase 2 tiene su propio smoke manual: `scripts/exact_batch_smoke.py` (ver `scripts/README.md`). Su corrida real usa conectores, así que la hace el Orchestrator o el usuario; `--dry-run` solo imprime el plan.

## Contexto `summary` y resumen diario (fase 5, D-095)

- `sdk.py`: las peticiones de los contextos `MAIL` y `SUMMARY` (`OWN_CLIENT_CONTEXTS`) corren en su propio cliente efímero, nunca en la sesión del chat. La redacción del resumen no lleva conversación.
- `local_tools.py`: `summary_run` (`mcp__jarvis__summary_run`), sin argumentos, que agenda el resumen después de la orden.
- `fake.py`: una petición `summary` se elige por su texto como cualquier orden de chat; el cassette de la redacción usa `match: {regex: "You write the daily briefing"}` (ver `tests/integration/test_summary_e2e.py`).
