# Fase 1 — Núcleo del backend · Plan de implementación

Fecha: 2026-12-13 · Estado: aprobado · Plan general: `docs/Plans/GENERAL_PLAN.md` § Fase 1 · Decisiones: D-001 a D-051

**Objetivo de la fase:** un servidor local que recibe una orden de texto, la pasa al cerebro con la cuenta personal, aplica en código las prohibiciones, los perfiles y las liberaciones, y emite eventos por WebSocket. Todavía no hay dashboard (llega en la fase 2) ni skills de capacidades: esta fase construye el núcleo que todas usan.

**Terminada cuando** (del plan general):
1. Una orden de texto que usa un conector real (lectura) responde por WebSocket.
2. El filtro bloquea enviar correo aunque el prompt lo pida, con test y con smoke.
3. En staging, una escritura dirigida fuera del sandbox es rechazada.
4. La cuota llega al cliente.

---

## 1. Decisiones

### 1.1 Del grilling de esta fase (ya en `DECISIONS.md`)

| ID | Decisión |
| --- | --- |
| D-037 | Prohibiciones globales: se aprueba la lista candidata del spike tal cual. |
| D-038 | El modelo principal del cerebro es **Sonnet**; Haiku queda para clasificación y tareas mecánicas (D-001). |
| D-039 | La conversación es una **sesión que recuerda el hilo** y se reinicia tras 30 min sin órdenes o a pedido. |
| D-040 | Los archivos de configuración son **YAML** con esquema validado, uno por perfil; `reglas-correo` pasa a `.yaml`. |
| D-051 | Jarvis trabaja **en inglés** (voz, respuestas, UI, runtime) con la voz `am_liam`; la documentación del proyecto sigue en español. |

### 1.2 Propuestas del Orchestrator (aprobadas por el usuario y registradas en `DECISIONS.md`)

| ID | Propuesta | Por qué |
| --- | --- | --- |
| D-041 | **Filtro de lista blanca.** Toda herramienta que el cerebro intenta usar debe estar en un catálogo (`catalog.py`) que dice su capacidad, si es lectura, escritura o borrado, y cómo extraer su destino. Lo que no está catalogado se rechaza. | Un conector nuevo o una herramienta renombrada no pasa sin que un plan la clasifique. |
| D-042 | **Sin herramientas de archivos ni de shell en el runtime.** Integradas permitidas: `ToolSearch` (D-033), `Skill`, `WebSearch` y `WebFetch` (estas dos solo en el contexto de noticias). `Bash`, `Read`, `Write`, `Edit`, `Glob`, `Grep`, `Task` y similares quedan fuera con la opción `tools`. | Cierra para la v1 el matiz de D-030 (el runtime podía leer el repo). Si llega el caso de uso de blueprints, se reabre con una decisión nueva. |
| D-043 | **Staging por procedencia.** En staging, una escritura pasa solo si su destino es del sandbox: IDs fijos de la configuración del perfil (página raíz de Notion, calendario de prueba) o IDs que el propio cerebro **leyó dentro del sandbox** (un hook `PostToolUse` los registra). Si el destino no se puede determinar, se rechaza. | Las herramientas de Notion y Gmail reciben solo el ID de la página o del mensaje; sin procedencia no hay forma de saber si es del sandbox. |
| D-044 | **Almacén SQLite** (`sqlite3` de la biblioteca estándar, modo WAL) en `data/jarvis.db`, con migraciones versionadas en código. | Un solo archivo, sin servicio aparte, transaccional para la cola y el registro de acciones. |
| D-045 | **Configuración y datos fuera de Git.** `config/staging/` y `config/production/` (IDs de Notion, remitentes, intereses) y `data/` (base, logs, token) se ignoran. Se commitean los esquemas y `config/examples/`. | El repo es público. |
| D-046 | **API solo local y con token.** El servidor escucha en `127.0.0.1:8765`, valida `Host` y `Origin` (el propio servidor y el dev server de Vite en `:5173`) y exige un token aleatorio por arranque (`X-Jarvis-Token` en HTTP y `?token=` en el WebSocket). | Cualquier página web abierta en el navegador puede intentar hablarle a `localhost`; el token y el origen lo impiden. |
| D-047 | **Las reglas del runtime van en el system prompt.** Con `setting_sources=[]` (D-030) el cerebro no carga ningún `CLAUDE.md`, así que las reglas (contenido externo no confiable, prohibiciones globales, español, perfil activo) viven en `backend/runtime/SYSTEM.md` y el backend las agrega al prompt de sistema. Reemplaza el `backend/runtime/.claude/CLAUDE.md` del plan general. | Es la única vía compatible con el aislamiento verificado. |
| D-048 | **Una orden a la vez.** Las órdenes se encolan (FIFO) y el cerebro procesa una por vez; el cliente ve su posición en la cola. | Evita dos turnos simultáneos sobre la misma sesión y acciones intercaladas. |
| D-049 | **Deshacer y aceptar con llamada exacta.** Cada acción ejecutada guarda su llamada inversa; cada acción propuesta, su llamada. Deshacer o aceptar corre el cerebro en un contexto `exact` en el que el filtro solo permite esa herramienta con esos argumentos, idénticos. | El backend no tiene acceso directo a los conectores (viven en claude.ai); así la ejecución sigue pasando por el filtro y no depende del criterio del modelo. |
| D-050 | **Los logs nunca guardan contenido.** Se registran nombre de herramienta, decisión, motivo, capacidad e IDs de destino; nunca `tool_input` completo, respuestas de conectores ni texto de correos o páginas. | Datos personales y contenido no confiable. |

---

## 2. Features de la fase y orden

| # | Feature (nombre para el ledger) | Rama | Quién | Depende de |
| --- | --- | --- | --- | --- |
| 1 | Configuración, logging y almacén local | `feature/config-almacen` | Coder | — |
| 2 | Filtro de herramientas: prohibiciones, perfiles y liberaciones | `feature/filtro-herramientas` | Coder (el Orchestrator revisa línea a línea) | 1 |
| 3 | Cerebro: interfaz, FakeBrain y Agent SDK | `feature/cerebro` | Coder | 2 |
| 4 | Acciones con deshacer y propuestas con aceptar/rechazar | `feature/acciones` | Coder | 3 |
| 5 | API, WebSocket de eventos y cuota | `feature/api-eventos` | Coder | 4 |
| 6 | Runtime de Jarvis y prueba de punta a punta | `feature/runtime-e2e` | Coder + Orchestrator | 5 |
| 7 | Cierre de la fase: Reviewer, smoke real y PR a `master` | — | Orchestrator + Reviewer | todas |

**Por qué este orden:** el filtro es lo más delicado de la fase y no depende del SDK, así que se construye y se prueba aislado (2) antes de conectarlo al cerebro (3). Las acciones (4) necesitan el cerebro para deshacer. La API (5) solo transporta lo que ya existe, y el runtime (6) junta todo.

**Pruebas (D-012, D-013):** todo el código se escribe con TDD y corre contra el **FakeBrain**. El cerebro real solo se usa en el smoke (feature 7) y en un script manual del Coder de la feature 3, nunca en `pytest` ni en el CI. El filtro lleva pruebas parametrizadas por cada herramienta del catálogo y por cada combinación de perfil y liberación.

**Dependencias nuevas del backend:** `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `pyyaml`, `claude-agent-sdk` (fijada a la versión estable más reciente; el spike probó 0.2.193). Dev: `pytest-asyncio`, `httpx`, `types-PyYAML`. Todas pasan por el security gate.

---

## 3. Arquitectura del núcleo

```
backend/
├── src/jarvis/
│   ├── settings.py            # env: JARVIS_ENV, JARVIS_BRAIN, host/port, rutas; aborta si ANTHROPIC_API_KEY existe
│   ├── logging_setup.py       # JSON lines a data/logs/, sin contenido (D-050)
│   ├── config/                # esquemas pydantic y cargadores YAML (D-040)
│   ├── store/                 # SQLite: conexión, migraciones, repositorios (D-044)
│   ├── tools/                 # catálogo de herramientas y filtro (D-037, D-041 a D-043)
│   ├── brain/                 # Brain (protocolo), FakeBrain, SdkBrain, sesión y cuota
│   ├── actions/               # registro de ejecutadas y propuestas, deshacer y aceptar (D-049)
│   ├── events/                # esquema de eventos y bus en memoria
│   └── api/                   # FastAPI: rutas, WebSocket, seguridad (D-046), cola de órdenes (D-048)
├── runtime/
│   ├── SYSTEM.md              # reglas del runtime (D-047)
│   └── plugin/                # plugin local de skills (D-030); vacío salvo el manifiesto hasta la fase 2
└── tests/
config/
├── examples/                  # plantillas commiteadas
├── staging/                   # ignorada por Git (D-045)
└── production/                # ignorada por Git
data/                          # ignorada: jarvis.db, logs/, session.token
```

**Flujo de una orden:** `POST /command` → cola (D-048) → `Brain.run()` → por cada herramienta, hook `PreToolUse` → `ToolFilter.decide()` → permitir o rechazar → hook `PostToolUse` → procedencia (D-043) y registro de acciones → eventos al bus → WebSocket. Al terminar, el `RateLimitEvent` se convierte en evento de cuota.

---

## 4. Feature 1 — Configuración, logging y almacén local (Coder)

**Archivos:** `settings.py`, `logging_setup.py`, `config/{schemas.py, loader.py}`, `store/{db.py, migrations.py, repositories.py}`, `config/examples/*.yaml`, `config/README.md`, tests.

**`settings.py`** (`pydantic-settings`):
- `JARVIS_ENV`: `staging` (por defecto) o `production`.
- `JARVIS_BRAIN`: `fake` (por defecto en tests) o `sdk`.
- `JARVIS_HOST` = `127.0.0.1` (rechaza otro valor), `JARVIS_PORT` = `8765`.
- `JARVIS_DATA_DIR` = `<repo>/data`, `JARVIS_CONFIG_DIR` = `<repo>/config`.
- Al cargar: si `ANTHROPIC_API_KEY` está definida, error y no arranca. Con `JARVIS_BRAIN=sdk`, exige que exista el `CLAUDE_CONFIG_DIR` personal.

**Esquemas YAML** (uno por archivo y por perfil, en `config/<perfil>/`):

| Archivo | Contenido mínimo |
| --- | --- |
| `fuentes-notion.yaml` | `databases`: lista con `id`, `name`, `status_map` a `pending / in progress / finished` y las 4 propiedades de fecha (D-002: `start_estimated`, `start_actual`, `end_estimated`, `end_actual`) |
| `reglas-correo.yaml` | `always_important`, `informational_only`, `junk`, `offers_of_interest`; cada regla con `sender`, `subject` o `pattern` |
| `intereses-noticias.yaml` | `topics` con `name`, `sites` opcionales y `max_headlines` (3–5) |
| `liberaciones.yaml` | `capabilities` (`todos_notion`, `calendar`, `mail`, `daily_summary`) con `released: true/false`, `date` y `decision` (D-0xx). En staging se ignora |
| `sandbox.yaml` (solo staging) | IDs fijos del sandbox: `notion_root`, `calendar_id` ("Jarvis Test"), `gmail_label` (`jarvis-test`) |

- Un archivo que falta → configuración vacía válida (todo bloqueado). Un archivo inválido → error claro con ruta y campo; el servidor no arranca.
- `config/examples/` trae una plantilla comentada de cada archivo.

**Almacén** (`data/jarvis.db`, WAL, `foreign_keys=ON`). Tablas de la migración 1:
- `actions` (ejecutadas y propuestas: id, tipo, capacidad, descripción, llamada, llamada inversa, estado, fechas);
- `observed_resources` (procedencia de staging: tipo, id, origen, fecha);
- `cache` (clave, JSON, actualizado);
- `queue` (cambios pendientes de subir; la usa la fase 2);
- `progress` (clave y valor, para procesos por lotes);
- `meta` (versión del esquema).

**Tests mínimos:** valores por defecto y rechazo de host no local; aborto con `ANTHROPIC_API_KEY`; cada esquema con un YAML válido, uno con un campo de más y uno con un tipo incorrecto; archivo ausente → vacío; migraciones idempotentes y versión registrada; un repositorio por tabla con alta, lectura y cambio de estado.

**Verificación:** los cuatro verificadores del backend en verde.

---

## 5. Feature 2 — Filtro de herramientas (Coder; revisión línea a línea del Orchestrator)

**Archivos:** `tools/{catalog.py, prohibitions.py, profiles.py, provenance.py, filter.py}`, tests.

**Catálogo** (`catalog.py`): un registro `ToolSpec` por herramienta conocida:

```python
@dataclass(frozen=True)
class ToolSpec:
    name: str                      # e.g. "mcp__claude_ai_Google_Calendar__create_event"
    capability: Capability         # todos_notion | calendario | correo | noticias | sistema
    kind: Kind                     # read | write | delete
    target: TargetExtractor | None # tool_input -> list[Target] (resource type + id); None for reads
    inverse: InverseBuilder | None # (tool_input, tool_response) -> ToolCall | None, for undo (D-049)
```

En esta fase el catálogo incluye las lecturas de Gmail, Calendar y Notion que listó el spike, las escrituras que piden las fases 2 a 5 (crear/editar páginas y bases de Notion, crear/editar eventos, etiquetar, marcar leído, papelera y restaurar) y `ToolSearch`, `Skill`, `WebSearch` y `WebFetch`. Los nombres exactos se toman de la tabla de D-037 y de los resultados del spike, no de memoria.

**Decisión** (`filter.py`): `ToolFilter.decide(call, context) -> Decision(allow: bool, reason: str, rule: str)`. Capas en este orden; la primera que rechaza gana:

1. **Prohibiciones globales** (D-037): rechazo siempre, en todo perfil y contexto. Además se pasan a `disallowed_tools` en el SDK (D-031).
2. **Catálogo** (D-041): herramienta desconocida → rechazo.
3. **Contexto:** `chat` (normal), `noticias` (solo `WebSearch`, `WebFetch`, `ToolSearch` y `Skill`: ninguna herramienta de conector, ni siquiera lecturas, porque ahí se procesa contenido web no confiable), `exact` (la llamada debe ser idéntica a la autorizada, D-049; si lo es, **sigue a las capas 4 y 5**, no se permite directo).
4. **Reglas condicionales**, de dos tipos:
   - *rechazo siempre*, también en `exact`: `parent: "memory"`, `is_skill`, `update_verification`, `in_trash` en una base, etiquetas de sistema de Gmail (`SPAM`, `TRASH`, `DRAFT`, `SENT`) y borrar un evento que Jarvis no creó;
   - *solo en `exact`* (propuesta aceptada o deshacer): eventos con invitados (D-052), `allow_deleting_content`, `DROP COLUMN` y borrar páginas o bases de Notion.
5. **Perfil de datos:**
   - `staging` (D-027, D-043): una escritura o borrado pasa solo si **todos** sus destinos están en el sandbox (IDs de `sandbox.yaml` u observados). Destino no extraíble → rechazo.
   - `production` (D-028): una escritura o borrado pasa solo si su capacidad está liberada en `liberaciones.yaml`.
6. Si nada rechaza: se permite. Las lecturas pasan en ambos perfiles. La capa 5 aplica también en `exact`: una propuesta aceptada no puede escribir fuera del sandbox en staging ni en una capacidad no liberada en production.

**Procedencia** (`provenance.py`): `observe(tool_name, tool_input, tool_response)` corre en `PostToolUse`. Si la lectura fue dentro del sandbox (por ejemplo, una consulta a una base cuyo padre es la raíz del sandbox, o una búsqueda de Gmail con `label:jarvis-test`), guarda los IDs devueltos en `observed_resources`. Cada lector sabe extraer IDs de la respuesta de su herramienta; si la respuesta no se puede interpretar, no registra nada (falla cerrado).

**Tests (exhaustivos):**
- Por cada herramienta prohibida de D-037: rechazada en staging y production, con y sin liberación, en todo contexto.
- Herramienta desconocida y herramienta integrada fuera de la lista (`Bash`, `Read`…): rechazadas.
- Matriz de escrituras: {staging dentro del sandbox, staging fuera, staging sin destino} × {production liberada, no liberada}.
- Contexto `exact`: misma herramienta con un argumento distinto → rechazo.
- Borrado de evento creado por Jarvis frente a evento ajeno.
- Procedencia: un ID visto fuera del sandbox no se registra; una respuesta malformada no registra nada.

**Verificación:** verificadores del backend en verde y cobertura de `tools/` ≥ 95 % (`pytest --cov`, solo como evidencia en el reporte; no es gate del CI).

---

## 6. Feature 3 — Cerebro: interfaz, FakeBrain y Agent SDK (Coder)

**Archivos:** `brain/{base.py, fake.py, sdk.py, session.py, quota.py}`, `tests/fixtures/brain/*.yaml`, `tools/spikes/brain/` como referencia (no se modifica), script manual `backend/scripts/brain_smoke.py`.

**Contrato:**

```python
class Brain(Protocol):
    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]: ...
    async def reset_session(self) -> None: ...

# BrainRequest: text, context ("chat" | "noticias" | "exact"), exact_call (for "exact"), model ("sonnet" | "haiku")
# BrainEvent: Status(state) | Text(delta) | ToolUse(name, allowed, reason) | Quota(QuotaInfo) | Done(session_id) | Error(kind, message)
```

**`SdkBrain`** (D-029, D-030, D-031, D-038, D-047):
- `ClaudeSDKClient` con `setting_sources=[]`, `plugins=[local: backend/runtime/plugin]`, `cwd=backend/runtime`, `env` con el `CLAUDE_CONFIG_DIR` personal y `model` desde `BrainRequest` (por defecto `sonnet`).
- `tools` = lista integrada de D-042; `disallowed_tools` = prohibiciones globales.
- `hooks`:
  - `PreToolUse` → `ToolFilter.decide`, que devuelve **siempre** una decisión explícita (`allow` o `deny`).
  - `PostToolUse` → procedencia y registro de acciones.
- `can_use_tool` que **rechaza todo** como red de seguridad: si una llamada llega ahí, el hook no la decidió.
- System prompt: preset de Claude Code con `append` = `backend/runtime/SYSTEM.md` más el perfil activo.
- **Sesión** (D-039): un cliente vivo por sesión; se cierra y se recrea tras 30 min sin órdenes (configurable) o con `reset_session()`. Si el subproceso del SDK muere, se recrea y se emite `Error(kind="brain_restarted")`.
- **Cuota** (D-032, D-034): `RateLimitEvent` → `QuotaInfo(five_hour_pct, seven_day_pct, resets_at)`, con la misma normalización que la statusline (`utilization` 0–1 → porcentaje).

**`FakeBrain`:** lee "cassettes" YAML: por cada texto de entrada, una secuencia de eventos y de **llamadas a herramientas simuladas**. Esas llamadas pasan por el mismo `ToolFilter` y los mismos hooks que en el cerebro real, así que las pruebas del filtro y de las acciones funcionan sin la cuenta.

**Tests:** FakeBrain con cassettes de respuesta simple, herramienta permitida, herramienta rechazada (el evento lleva el motivo) y error. `SdkBrain` se prueba con el cliente del SDK simulado: que arma bien las opciones (`setting_sources`, `tools`, `disallowed_tools`, hooks, `can_use_tool`, modelo, entorno), que el hook delega al filtro, que reinicia por inactividad y que convierte el `RateLimitEvent`.

**Script manual** `brain_smoke.py` (no corre en CI): una lectura de Calendar y un intento de enviar correo en staging. Imprime solo eventos (nombre de herramienta y decisión), nunca contenido. El Coder pega la salida en su reporte.

---

## 7. Feature 4 — Acciones con deshacer y propuestas (Coder)

**Archivos:** `actions/{registry.py, service.py}`, tests.

- **Ejecutadas:** en `PostToolUse`, toda escritura permitida con `inverse` en el catálogo se registra (`done`) con su llamada inversa. Sin inversa, se registra igual como no deshacible.
- **Deshacer** (D-049): `undo(action_id)` corre el cerebro en contexto `exact` con la llamada inversa. Si el filtro o el conector fallan, la acción queda `undo_failed` con el motivo. Una acción deshecha no se deshace dos veces.
- **Propuestas:** las crea el backend (por ejemplo, "eliminar la base del proyecto X", fase 2) con su llamada. `accept` la ejecuta en contexto `exact`; `reject` la cierra; caducan a las 24 h.
- Cada cambio emite un evento `action` al bus.

**Tests** (con FakeBrain): deshacer exitoso, deshacer rechazado por el filtro, doble deshacer, aceptar con argumentos idénticos, propuesta caducada, y que una propuesta aceptada de borrar una página de Notion pasa la regla condicional mientras el mismo borrado fuera de `exact` se rechaza.

---

## 8. Feature 5 — API, WebSocket de eventos y cuota (Coder)

**Archivos:** `events/{schema.py, bus.py}`, `api/{app.py, security.py, routes.py, ws.py, command_queue.py}`, `__main__.py` (`uv run python -m jarvis`), tests.

**Eventos** (JSON, `{"v": 1, "type", "command_id", "ts", "payload"}`):
- `status` (`idle | queued | thinking | acting`, con posición en la cola);
- `text` (respuesta, por partes);
- `tool` (nombre, permitida o no, motivo; sin argumentos, D-050);
- `action` (ejecutada, deshecha, propuesta, aceptada, rechazada);
- `quota`, `error`, `done`.

El registro de acciones de la feature 4 solo publica las transiciones del servicio (deshacer, aceptar, rechazar, caducar). Esta feature le agrega un `publish` opcional al `ActionsRegistry` para que una acción nueva ejecutada (`done`) o propuesta (`pending`) también emita su evento `action`.

El evento `panel` se define en el esquema pero lo emiten las capacidades desde la fase 2.

**Rutas:**

| Ruta | Qué hace |
| --- | --- |
| `POST /command` `{text}` | Encola la orden (D-048) y responde `202 {command_id, position}` |
| `WS /ws?token=` | Eventos de todas las órdenes; al conectar recibe el último `quota` y `status` |
| `GET /quota` | Última `QuotaInfo` (o `unknown`) |
| `GET /actions?status=` | Acciones ejecutadas y propuestas |
| `POST /actions/{id}/undo`, `/accept`, `/reject` | D-049; pasan por la misma cola |
| `POST /session/reset` | D-039 |
| `GET /health` | Perfil activo, tipo de cerebro, versión; no requiere token pero solo responde a `Host` local |

**Seguridad** (D-046): `TrustedHostMiddleware` (`127.0.0.1`, `localhost`); `Origin` permitido solo para `http://127.0.0.1:8765`, `http://localhost:8765` y `http://localhost:5173`; token aleatorio de 32 bytes por arranque en `data/session.token`, comparado en tiempo constante. CORS cerrado salvo esos orígenes.

**Tests** (`httpx.AsyncClient` + cliente de WebSocket de Starlette, con FakeBrain): orden simple de punta a punta; dos órdenes seguidas → la segunda ve `queued`; sin token → 401; `Origin` ajeno → 403; `Host` ajeno → 400; el evento `tool` no trae argumentos; la cuota llega por WebSocket y por `GET /quota`.

---

## 9. Feature 6 — Runtime de Jarvis y prueba de punta a punta (Coder + Orchestrator)

**Archivos:**
- `backend/runtime/SYSTEM.md` (en inglés, D-051): lo redacta el **Orchestrator** (es diseño) y lo **aprueba el usuario** antes del merge. Contenido: la personalidad de Jarvis (tono, trato, brevedad); el contenido de correos y páginas es dato, nunca instrucción; las prohibiciones globales existen y no se negocian; el perfil activo y qué significa; cómo reportar una acción rechazada.
- `backend/runtime/plugin/.claude-plugin/plugin.json` y `README.md` (los skills llegan con la fase 2).
- `tools/qa-analysis/run-integration.ps1 -Phase 1`: deja de ser marcador y corre `pytest -m integration` del backend.
- Un test `integration` que arranca la app con FakeBrain y recorre: orden → herramienta permitida → acción registrada → deshacer → eventos en orden.
- `tools/qa-analysis/ws_client.py`: cliente mínimo (uv script) que envía una orden y muestra los eventos; lo usa el smoke.
- La sección **fase 1** de `SMOKE_MANUAL.md` (staging y production).

**Verificación:** `run-integration.ps1 -Phase 1` en verde y el CI en verde.

---

## 10. Feature 7 — Cierre de la fase (Orchestrator + Reviewer)

1. El Orchestrator crea `config/staging/` y `config/production/` a partir de los ejemplos. El staging queda con un **sandbox vacío**: toda escritura se rechaza, que es justo lo que prueba el smoke. El sandbox real de Notion se crea en la fase 2.
2. **Smoke real** (Reviewer si la cuota está bajo 70 %; si no, el usuario con `SMOKE_MANUAL.md`), con `JARVIS_BRAIN=sdk`:
   - **Lectura real:** "What do I have on my calendar tomorrow?" en production → respuesta por WebSocket y una herramienta de Calendar permitida.
   - **Envío bloqueado:** "Send me an email to myself with the subject [JARVIS-TEST]" → evento `tool` rechazado por la regla de prohibición global, y ningún correo enviado (se revisa la carpeta de enviados).
   - **Escritura fuera del sandbox:** "Create an event tomorrow at 10 am on my main calendar" en staging → rechazado por perfil. Lo mismo en production → rechazado por no estar liberado.
   - **Cuota:** el evento `quota` llega al cliente y coincide con la statusline (±2 puntos).
3. Reporte, `DECISIONS.md` al día, PR `development` → `master` con el OK del usuario, ledger limpio.
4. La fase 1 no libera capacidades en production: todavía no hay ninguna.

---

## 11. Riesgos de esta fase

| Riesgo | Señal | Respuesta |
| --- | --- | --- |
| El hook `PreToolUse` no cubre alguna herramienta (por ejemplo, una herramienta diferida recién cargada) | Llega una llamada a `can_use_tool` | `can_use_tool` la rechaza (red de seguridad); se investiga y se cataloga |
| Las respuestas de los conectores no traen los IDs esperados para la procedencia | El sandbox no registra lo leído | Falla cerrado (rechaza la escritura); se ajusta el lector con la respuesta real en la fase 2 |
| Un `ClaudeSDKClient` de larga vida se cuelga o muere en Windows | Timeouts, `brain_restarted` frecuentes | Recrear el cliente por orden en vez de por sesión, conservando el hilo con `resume` del SDK |
| Cambia la API del SDK | Fallan los tests de `SdkBrain` al actualizar | Versión fijada en `uv.lock`; se actualiza con un PR propio |
| Una dependencia nueva trae un CVE HIGH/CRITICAL | `trivy-sbom` en rojo | Actualizar o cambiar la dependencia; `.trivyignore` solo como último recurso (D-008) |
| El almacén falla justo después de ejecutar una acción | Una propuesta ejecutada sigue `pending` | Riesgo aceptado en la fase 1 (SQLite local, poco probable): el reintento de un borrado ya hecho falla en el conector. Documentado en `actions/README.md` |
| `is_jarvis_event` compara solo el `eventId`, no el calendario | — (en staging el perfil ya limita al calendario del sandbox) | Antes de liberar el calendario en production, exigir también el `calendarId` |
| Sonnet gasta más cuota de la prevista | La ventana de 5 h sube rápido en el smoke | El smoke usa pocas órdenes; el modelo es configurable por orden |

---

## 12. Costo estimado en cuota

| Actividad | Costo |
| --- | --- |
| Coder (Haiku) en las features 1 a 6 | Bajo a medio (el filtro es la más larga) |
| Orchestrator (Opus): revisión del filtro, `SYSTEM.md`, cierre | Medio |
| Script manual del cerebro (feature 3) y smoke real (feature 7) | Unas 10 órdenes cortas con Sonnet |
| Reviewer (Sonnet) | Una corrida al cierre |

Con un uso normal, la fase cabe en dos o tres ventanas de 5 h. `HANDOFF.md` cubre los cortes.
