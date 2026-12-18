# Fase 2 — Dashboard base y TO-DOs · Plan de implementación

Fecha: 2026-12-16 · Estado: aprobado por el usuario (2026-12-16) · Plan general: `docs/Plans/GENERAL_PLAN.md` § Fase 2 · Decisiones: D-001 a D-052 y D-053 a D-058 (este plan)

**Objetivo de la fase:** el dashboard ya existe y los TO-DOs de Notion funcionan de punta a punta: se ven (Hoy / Mañana), se marcan con un clic o con una orden, se guardan al instante en la cola local y se sincronizan con Notion en lote. Jarvis administra la estructura de proyectos de Notion con deshacer y con confirmación para eliminar.

**Terminada cuando** (del plan general, ajustado a la estructura nueva):
1. Con FakeBrain, Playwright cubre marcar un TO-DO, recargar sin perderlo y sincronizar.
2. En staging, un cambio de estado llega a la base del sandbox con su fecha real (D-003).
3. En staging, crear un proyecto (con su tablero de TO-DOs) y eliminarlo funciona: crear tiene deshacer y eliminar (el proyecto y sus TO-DOs) pasa por una propuesta que el usuario acepta.
5. El dashboard de Notion muestra las métricas globales en vivo (D-053) en staging y en production.
4. En production (solo lectura), el panel muestra los TO-DOs reales de hoy y mañana.

---

## 1. Contexto y hallazgos

### 1.1 Respuestas del usuario (grilling de esta fase)

- Autorizó al Orchestrator a usar el conector de Notion para crear el sandbox y capturar la forma real de las respuestas.
- Su Notion actual no está ordenado: **se empieza de cero**, con una página de TO-DOs por proyecto y un dashboard general.
- Sus bases no tienen las 4 fechas de D-002: la estructura nueva las trae de origen.
- **Lecturas de Notion:** solo con Refresh o cuando una orden lo necesita (p. ej. "check what is on the agenda for today", o una orden que cambia TO-DOs). Nunca al abrir el dashboard por sí solo.
- **Métricas globales en Notion** (segunda ronda): arriba del dashboard de Notion quiere ver de un vistazo cuánto trabajo tiene, cuánto le falta y a qué ritmo trabaja. Para lo urgente usa Jarvis; el dashboard de Notion solo da la idea mental. Eligió: **una base global de TO-DOs** (para que las métricas sean nativas y en vivo), las cuatro familias de métricas (carga de trabajo, ritmo, tiempo y puntualidad, avance por proyecto), **solo en Notion** (no en el dashboard web), y que al finalizar un proyecto Jarvis **proponga eliminarlo** con sus TO-DOs.

### 1.2 Sandbox creado (2026-12-16, por el Orchestrator)

En el workspace personal (un solo workspace conectado, a nombre del usuario):

```
Jarvis Sandbox (página raíz; su ID está en config/staging/sandbox.yaml → notion_root)
├── Projects (base: Name, Status Planned/Active/Finished, End (estimated), TO-DOs ← relación)
│   └── Sandbox Project A (fila, Active; su página muestra un tablero "TO-DOs" filtrado por el proyecto)
├── All TO-DOs (base global: Name, Status Pending/In progress/Finished, Project → Projects,
│              Start (estimated), Start (actual), End (estimated), End (actual),
│              fórmulas Overdue (1/0), Due this week (1/0), Cycle days, Delay days)
│   └── 6 TO-DOs de prueba: hoy, mañana, atrasado, en curso sin fecha, terminado a tiempo, terminado tarde
├── Overview (vista dashboard: no se usa, exige Business)
└── 9 gráficos de métricas, cada uno en un plegable, arriba de la página (ver § 1.3)
```

Quedan del primer intento (una base por proyecto) una base "TO-DOs" dentro de "Sandbox Project A" con 5 filas: Jarvis no la usa. Se puede borrar a mano en Notion; el borrado desde la sesión de desarrollo lo bloqueó el control de permisos.

### 1.3 Métricas en Notion (validadas en el sandbox)

La vista `dashboard` (que agrupa widgets) exige el plan **Business** de Notion. El usuario tiene **Education Plus**, que permite gráficos ilimitados; el plan Free permite uno solo. Por eso las métricas son **9 gráficos sueltos** (`create-view` tipo `chart` con `parent_page_id`) sobre `All TO-DOs`, arriba de la página raíz. **Cada gráfico va dentro de un bloque plegable (toggle) con su nombre**, para que el usuario abra solo la métrica que le interesa y la página no ocupe espacio. Notion los recalcula solo (también si se edita en Notion sin Jarvis).

Cómo se arma (validado en el sandbox): se crean los gráficos (quedan al final de la página) y después se meten en los plegables con `notion-update-page`: con `update_content`, se reemplaza la etiqueta `<database url=…>` del gráfico por `<toggle>Nombre\n\n<database url=…></database>\n</toggle>`, o con `replace_content` se reacomoda toda la página conservando todas las etiquetas `<database>`. El bloque se mueve, no se recrea: conserva su ID y su configuración. En el `fetch`, los gráficos aparecen como `<database … inline="true"></database>` sin título y en el orden en que se crearon; para saber cuál es cuál se hace `fetch` del bloque (su vista trae el `name`). La vista `dashboard` "Overview" que se creó primero en el sandbox no se usa.

| Gráfico | Configuración |
| --- | --- |
| Open TO-DOs | número, cuenta, filtro `Status != Finished` |
| In progress | número, cuenta, filtro `Status = In progress` |
| Overdue | número, suma de la fórmula `Overdue` (1 si no está terminado y el fin estimado ya pasó) |
| Due in the next 7 days | número, suma de la fórmula `Due this week` |
| Finished in the last 7 days | número, cuenta, filtros `Status = Finished` y `End (actual) >= one_week_ago` |
| Average days from start to finish | número, promedio de `Cycle days` (fin real − inicio real) en terminados |
| Average days late vs. estimated end | número, promedio de `Delay days` (fin real − fin estimado) en terminados |
| Finished TO-DOs over time | columnas por `End (actual)` (por día; se puede pasar a semanas en Notion) |
| TO-DOs by project and status | barras por `Project`, apiladas por `Status` |

Hallazgos: el filtro de una vista sobre una fórmula no se aplica (por eso `Overdue` y `Due this week` son 1/0 y se suman); `create-view` con `parent_page_id` agrega el gráfico al final de la página, así que en production se crean antes que el resto del contenido; si el usuario baja al plan Free, solo queda visible el primer gráfico; por API las fórmulas llegan como referencias `formulaResult://…`, no como valores, así que **Jarvis no las lee**: calcula Hoy/Mañana por su cuenta.

### 1.4 Forma real de las respuestas de Notion (capturada; los IDs van como placeholders)

| Herramienta | Forma de la respuesta | Consecuencia |
| --- | --- | --- |
| `notion-create-pages` | `{"pages":[{"id": "<uuid con guiones>", "url": "https://app.notion.com/p/<32hex>?pvs=204", "properties": {...}}]}` | Coincide con lo supuesto. La URL usa **`app.notion.com/p/<id>`**, no `notion.so`. |
| `notion-create-database` | `{"result": "<texto>"}` con `<database url=".../p/<db>">`, `<ancestor-path>` (`<parent-page>`, `<ancestor-N-data-source url="collection://...">`, `<ancestor-N-database>`, `<ancestor-N-page>`) y `<data-source url="collection://<uuid>">` | La base y su **data source tienen IDs distintos**. El `ancestor-path` llega hasta la raíz: sirve para la procedencia. |
| `notion-query-data-sources` (modo `rows`) | `{"results":[{"Name": "...", "Status": "...", "date:<Prop>:start": "YYYY-MM-DD", "date:<Prop>:is_datetime": 0, ..., "url": "https://app.notion.com/p/<32hex>"}], "has_more": false}` | **No hay campo `id`:** el ID de la fila sale de `url`. Las fechas vacías no traen `:start`. El filtro por grupo de estado funciona (`status_is_not` + `is_group: complete`). |
| `notion-query-data-sources` sobre `All TO-DOs` | igual, y además `"Project": "[\"https://app.notion.com/p/<32hex>\"]"` (**texto JSON** con URLs) y cada fórmula como `"formulaResult://<ds>/<page>/<prop>"` | El lector parsea `Project` como JSON e ignora las fórmulas. |
| `notion-create-view` | `{"result": "Created view \"<name>\" (<type>) — view://<uuid>\n\n<view url=\"view://<uuid>\">{json de la vista}</view>"}` | El ID de la vista sale de `view://`. |
| `notion-update-page` (`update_properties`) | `{"page_id": "<uuid>"}` | No devuelve los valores anteriores: la inversa se arma con lo que el backend ya tenía en caché. |
| `notion-fetch` (página) | `{"metadata":{"type":"page"}, "title", "url", "text": "<page>...<ancestor-path>...<properties>{json}</properties>...", "path": "Jarvis Sandbox / Projects / Sandbox Project A / TO-DOs", ...}` | `ancestor-path` completo. |
| `notion-restore-pages` | `{"results":[{"id", "url", "type": "page", "title"}]}` | |
| `notion-delete-pages` sin `user_confirmed` | error `{"code":"validation_error","message":"Nothing was moved to Trash...","additional_data":{...},"request_id"}` | Forma de los errores del conector. |
| Error de validación | `{"code":"validation_error","message":"...","request_id":"..."}` | `is_connector_error` debe reconocer `code` + `message`. |
| `notion-delete-pages` confirmado | **sin capturar** (el control de permisos de la sesión de desarrollo bloqueó el borrado) | Se captura en la feature 7 con el propio Jarvis en staging. Hasta entonces, el lector falla cerrado. |

Además: los modos `sql` **y** `rows` de `notion-query-data-sources` comparten un cupo del workspace en planes que no son Business (se agotó en el smoke de la feature 4; corregido el 2026-12-17). El modo `view` no tiene ese cupo: **el Refresh consulta vistas guardadas "Jarvis · Open" (D-060).**

---

## 2. Decisiones

### 2.1 Propuestas del Orchestrator (para aprobar con este plan)

| ID | Propuesta | Por qué |
| --- | --- | --- |
| D-053 | **Estructura de Notion de Jarvis (reemplaza la parte de D-002 que hablaba de "cada base").** Una página raíz (`Jarvis` en production, `Jarvis Sandbox` en staging) con: arriba, los **9 gráficos de métricas** del § 1.3, cada uno en un bloque plegable (nativos y en vivo; requieren Plus o Education Plus), la base **Projects** (`Name`, `Status` Planned/Active/Finished, `End (estimated)`) y **una sola base global `All TO-DOs`** (`Name`, `Status` Pending/In progress/Finished, `Project` → Projects, las 4 fechas de D-002 y las fórmulas `Overdue`, `Due this week`, `Cycle days`, `Delay days`). Cada proyecto es una fila de Projects y su página muestra un tablero de sus TO-DOs (vista filtrada). En production, las dos bases viven en una subpágina `Data` y la raíz muestra primero los gráficos y debajo las vistas enlazadas de Projects y de TO-DOs. | Una página de TO-DOs por proyecto más un dashboard general con métricas globales en vivo, como pidió el usuario; las métricas nativas de Notion solo funcionan sobre una base. Además, Refresh lee una sola base. |
| D-054 | **`fuentes-notion` v2.** Registra `root_page_id`, `projects: {database_id, data_source_id}` y `todos: {database_id, data_source_id, project_property, status_map, dates}`. Como hay una sola base de TO-DOs, **crear o eliminar proyectos no cambia el archivo**: se escribe una vez al montar la estructura (con aprobación, D-040) y después solo a mano. | Desaparece la necesidad de que el backend escriba configuración. |
| D-055 | **Lecturas y escrituras deterministas ("exact batch").** Refresh y sincronizar no dependen del texto del modelo: el backend dicta las llamadas exactas (una lista), el cerebro las ejecuta en contexto `exact` con **Haiku** y el backend lee los datos del `tool_response` capturado en `PostToolUse`. En `exact`, cada llamada autorizada se permite **una sola vez**; cualquier otra se rechaza. Extiende D-049 de una llamada a una lista. | El panel tiene que mostrar datos fieles y baratos; el modelo solo transporta. |
| D-056 | **Herramientas locales de Jarvis** (servidor MCP en proceso del SDK, prefijo `mcp__jarvis__`): `todos_list` (lee la caché, sin gastar Notion), `todo_set_status` (encola el cambio, la misma ruta que el clic), `todos_refresh` (pide una lectura de Notion), `project_create` y `project_finish`. Se catalogan como cualquier herramienta (D-041) con capacidad `todos_notion`. | El diseño exige que la voz y el clic recorran la misma ruta (cola local). Así una orden no escribe en Notion directamente y responder "qué tengo hoy" no gasta Notion. |
| D-057 | **Cuándo se lee Notion.** Solo con: el botón Refresh, `todos_refresh` (la pide el modelo cuando la orden necesita datos frescos), y automáticamente después de una orden que **escribió** en una base registrada en `fuentes-notion`. Nunca al abrir el dashboard. La sincronización de la cola corre al pedirla, al cerrar la app y al arrancar si quedó algo pendiente (diseño § 9.4). | Respuesta del usuario: leer solo cuando hace falta, para cuidar la cuota. |
| D-058 | **Token para el dashboard.** FastAPI sirve `frontend/dist` y entrega `index.html` con el token del arranque en `<meta name="jarvis-token">`. En desarrollo, un plugin de Vite lee `data/session.token` y lo inyecta igual. Otro sitio web no puede leer ese HTML (misma política de origen y la validación de Origin de D-046). | Es la forma más simple de dar el token solo a la propia página. |

### 2.2 Decisiones que se mantienen

- D-002 y D-003 (4 fechas y fechas reales), D-021 (barra de órdenes), D-027/D-043 (sandbox y procedencia), D-028 (production bloqueada hasta liberar), D-037 (prohibiciones), D-041 (catálogo), D-046 (API local con token), D-049 (exactas), D-050 (sin contenido en logs), D-051 (producto en inglés: la UI va en inglés).
- **"Hoy" y "Mañana"** usan el fin estimado y la zona horaria local de la PC. "Hoy" incluye los atrasados y los `in progress` sin fecha (D-001). Los `finished` no se muestran.

---

## 3. Features de la fase y orden

| # | Feature (nombre para el ledger) | Rama | Quién | Depende de |
| --- | --- | --- | --- | --- |
| 1 | Plan de la fase 2, sandbox de Notion y decisiones D-053 a D-058 | `feature/plan-fase-2` | Orchestrator | — |
| 2 | Lectores reales de Notion y `fuentes-notion` v2 | `feature/notion-lectores` | Coder (el Orchestrator revisa la procedencia) | 1 |
| 3 | Llamadas exactas en lote y herramientas locales | `feature/exact-lote` | Coder (el Orchestrator revisa el filtro) | 2 |
| 4 | TO-DOs: lectura, caché, cola local y sincronización | `feature/todos-backend` | Coder | 3 |
| 5 | Proyectos de Notion: crear, finalizar y eliminar con propuesta | `feature/proyectos-notion` | Coder | 4 |
| 6 | Dashboard base: distribución, barra de órdenes, cuota y acciones | `feature/dashboard-base` | Coder | 3 (puede ir en paralelo con 4 y 5 si la cuota lo permite) |
| 7 | Panel de TO-DOs y pruebas e2e | `feature/panel-todos` | Coder | 4, 5, 6 |
| 8 | Cierre de la fase: Reviewer, smoke real y PR a `master` | — | Orchestrator + Reviewer | todas |

**Pruebas (D-012, D-013):** TDD; todo corre contra el FakeBrain con cassettes construidas con las **formas reales** del § 1.4 (IDs ficticios). Backend: los cuatro verificadores. Frontend: `vitest`, `eslint`, `tsc --noEmit` y `npm run build`. E2E con Playwright por `tools/qa-analysis/run-e2e.ps1 -Phase 2` (local y en el cierre; no en el CI).

**Dependencias nuevas:** frontend `react`, `react-dom`, `typescript`, `vite`, `@vitejs/plugin-react`, `tailwindcss`, `framer-motion`, `vitest`, `@testing-library/react`, `jsdom`, `eslint` (+ config de TS/React), `@playwright/test`. Backend: ninguna nueva salvo lo que traiga el SDK para el servidor MCP en proceso. Todas pasan por el security gate (D-008); el `package-lock.json` se commitea para que Trivy lo escanee.

---

## 4. Feature 2 — Lectores reales de Notion y `fuentes-notion` v2 (Coder)

**Archivos:** `tools/{responses.py, targets.py, provenance.py, catalog.py}`, `config/{schemas.py, loader.py}`, `config/examples/fuentes-notion.yaml`, `actions/registry.py` (`is_connector_error`), fixtures `backend/tests/fixtures/notion/*.json` (formas del § 1.4 con IDs ficticios), tests.

- **IDs:** `normalize_notion_id` acepta `https://app.notion.com/p/<32hex>[?...]` además de `notion.so`. Las filas de `query-data-sources` se identifican por su `url`.
- **Procedencia (D-043) con `ancestor-path`:** una respuesta de `create-database`, `create-pages` o `fetch` cuyo `ancestor-path` contiene `notion_root` registra los IDs nuevos (página, base y data source). Las filas de una consulta `rows` a un data source ya observado registran sus IDs (por `url`). Todo lo que no se pueda interpretar no registra nada.
- **Errores del conector:** `is_connector_error` reconoce `{"code", "message"}` además de `isError` y `error`.
- **`fuentes-notion` v2** (D-054): `root_page_id`, `projects: {database_id, data_source_id, status_map}`, `todos: {database_id, data_source_id, project_property, status_map, dates}`. Archivo ausente → vacío válido. Solo lectura desde código.
- **Catálogo:** se agrega `notion-create-view` (escritura, capacidad `todos_notion`, destino = `parent_page_id` o `database_id`; la usa crear un proyecto) y `notion-update-view` queda prohibida en el runtime (el dashboard de métricas no lo toca Jarvis).
- **Tests:** cada lector con su fixture real; una URL `app.notion.com`; procedencia dentro y fuera del sandbox (un `ancestor-path` sin la raíz no registra nada); respuesta malformada → nada; `fuentes-notion` v2 válido, ausente (vacío) e inválido (error con ruta y campo). No hay escritor del archivo (D-054: solo lectura desde código).

## 5. Feature 3 — Llamadas exactas en lote y herramientas locales (Coder; el Orchestrator revisa el filtro)

**Archivos:** `brain/{base.py, sdk.py, fake.py, hooks.py}`, `tools/{filter.py, catalog.py, names.py}`, `brain/local_tools.py` (servidor MCP en proceso), tests.

- **Exact batch (D-055):** `BrainRequest.exact_calls: list[ToolCall]` (la forma de una sola llamada se mantiene como lista de uno). El filtro lleva la cuenta: cada llamada autorizada pasa una vez; una repetida o distinta se rechaza con `rule="context"`. `SdkBrain` arma una instrucción fija que enumera las llamadas en orden; modelo `haiku`. Un `ExactCollector` recibe `(call, response)` de cada `PostToolUse` (lecturas incluidas) y el llamador obtiene la lista de respuestas en orden; las llamadas que no llegaron quedan como `not_executed`.
- **Herramientas locales (D-056):** servidor MCP en proceso del SDK, nombre `jarvis`. Cada herramienta es una función async del backend con un esquema de entrada fijo; las implementa la feature 4 y 5 (aquí solo el registro, el catálogo y el cableado, con implementaciones de prueba). Entran al catálogo como `Kind.READ` (`todos_list`) o `Kind.WRITE` local (`todo_set_status`, `project_create`, `project_finish`, `todos_refresh`), con el destino que corresponda; pasan por el filtro igual que todo (D-041). `tools` del SDK incluye `mcp__jarvis__*`.
- **FakeBrain:** soporta `exact_calls` (sin cassette, emite cada llamada con la respuesta de `exact.yaml` o de un mapa por nombre de herramienta) y las herramientas locales en cassettes.
- **Script manual** `backend/scripts/exact_batch_smoke.py` (no va en CI): en staging, una lectura exacta en lote de 2 data sources del sandbox con Haiku; imprime solo nombres, decisiones y cuántas filas devolvió cada una. Lo corre el Coder y pega la salida.
- **Resultado del smoke real (2026-12-17):** el servidor MCP en proceso funciona en Windows; Haiku ejecuta el lote en orden; las respuestas MCP llegan como texto JSON y se normalizan una vez en el `ToolGate`. En una de dos corridas Haiku agregó argumentos a `todos_list` y el filtro la rechazó (`context`): **los lotes exactos llevan solo llamadas a conectores**; las herramientas locales las usa el modelo en órdenes normales.
- **Tests:** lote de 3 lecturas en orden; una llamada repetida → rechazada; una llamada fuera de la lista → rechazada; una que no se ejecuta → `not_executed`; las prohibiciones y el perfil siguen aplicando dentro del lote; una herramienta local no catalogada → rechazada.

## 6. Feature 4 — TO-DOs: lectura, caché, cola local y sincronización (Coder)

**Archivos:** `todos/{model.py, parse.py, views.py, service.py, sync.py}`, `api/routes.py` (rutas nuevas), `events/schema.py` (payload del panel), tests.

- **Modelo:** `Todo(id, database_id, project, name, status: pending|in_progress|finished, start_estimated, start_actual, end_estimated, end_actual, url)`. `parse.py` convierte una fila `rows` con el `status_map` y las `dates` de su base; una fila que no se puede interpretar se descarta y se cuenta (sin loguear contenido).
- **Vistas (`views.py`, puro):** `today(todos, now)` = fin estimado ≤ hoy (atrasados marcados) + `in_progress` sin fecha; `tomorrow(todos, now)` = fin estimado = mañana; nunca `finished`. La zona horaria es la local (inyectable en tests).
- **Refresh:** `TodosService.refresh()` arma un lote exacto con **una** consulta `query-data-sources` a `All TO-DOs` (`rows`, filtro `status_is_not` grupo `complete`, `limit 100`, paginando con `next_cursor` si `has_more`) más una a Projects (nombres de los proyectos activos), lo corre por la cola de órdenes (D-048). **En staging**, si las bases de `fuentes-notion` todavía no están observadas (D-043), el lote empieza con un `notion-fetch` de cada base (Projects y All TO-DOs): su `ancestor-path` llega a `notion_root` y registra la base y su data source; sin eso, las filas no quedan como del sandbox y los cambios de estado se rechazarían. La observación se guarda en el store, así que pasa una sola vez. Después de leer, el backend guarda el resultado en `cache` (`todos` y `projects`, con la hora). `Project` se resuelve a nombre con la lectura de Projects. Emite `panel` `{panel: "todos", data: {today, tomorrow, updated_at, pending_sync}}`.
- **Cola local (diseño § 9.4, D-003):** `set_status(todo_id, status)` guarda en `queue` (un cambio por TO-DO: el último gana; volver al estado original lo cancela), actualiza la caché al instante y emite el panel. `sync()` arma un lote exacto de `notion-update-page` con `Status` y la fecha real que toca (`Start (actual)` = hoy al pasar a `in_progress` si estaba vacía; `End (actual)` = hoy al pasar a `finished`). Cada cambio subido queda como acción `done` con su inversa (los valores previos de la caché). Los fallidos quedan `failed` en la cola y se reintentan en la siguiente sincronización.
- **Cuándo:** sincroniza al pedirlo (`POST /todos/sync`), al cerrar la app (lifespan, con timeout) y al arrancar si hay pendientes. Refresh automático tras una orden que escribió en una base registrada (D-057).
- **Herramientas locales:** `todos_list` (devuelve hoy y mañana desde la caché, en texto breve para el modelo), `todo_set_status`, `todos_refresh`.
- **Rutas:** `GET /todos` (caché + `pending_sync`), `POST /todos/refresh`, `POST /todos/{id}/status {status}`, `POST /todos/sync`. Todas con token; las que llaman al cerebro pasan por la cola.
- **Tests:** vistas con los 5 casos del sandbox (hoy, mañana, atrasado, en curso sin fecha, terminado oculto) y bordes de medianoche; parseo con la fixture real; la cola coalesce y cancela; la sincronización escribe la fecha real correcta y no la pisa si ya existe; un fallo parcial deja los demás subidos; el panel se emite tras cada cambio.

## 7. Feature 5 — Proyectos de Notion (Coder)

**Archivos:** `todos/projects.py`, `actions/` (propuesta nueva), `backend/runtime/plugin/skills/todos/SKILL.md`, tests.

- **Crear (`project_create(name, end_estimated?)`):** fila en Projects (`create-pages`, Status `Active`) y, en un segundo paso con el ID devuelto, el tablero de sus TO-DOs en su página (`create-view` tipo `board` sobre `All TO-DOs`, `FILTER "Project" = <id>`, agrupado por `Status`). Deshacer = enviar la fila del proyecto a la papelera (`notion-delete-pages` en exacto, con su inversa de restaurar).
- **Crear TO-DOs:** por orden ("add a task to <project> due Friday"), el modelo crea la fila en `All TO-DOs` con `Project` y `End (estimated)`; acción con deshacer. Refresh automático después (D-057).
- **Finalizar (`project_finish(project)`):** cambia el `Status` del proyecto a `Finished` (acción con deshacer) y crea la **propuesta** "Delete <project> and its N TO-DOs" (D-037: borrar páginas solo en exacto). Aceptar → lote exacto de `notion-delete-pages` (hasta 20 IDs por llamada: el proyecto y sus TO-DOs, leídos de la caché tras un Refresh), con la inversa `restore-pages`. Rechazar → todo queda (y sigue contando en las métricas).
- **Editar:** renombrar un proyecto o un TO-DO y cambiar fechas estimadas pasan por el modelo con las herramientas normales (`update-page`, con deshacer cuando hay valores previos en caché).
- **Skill `todos`** (en inglés, D-051): cómo responder "qué tengo hoy" con `todos_list`, cuándo pedir `todos_refresh`, que los cambios de estado van por `todo_set_status` (nunca `update-page` directo sobre un TO-DO), y cómo crear o finalizar proyectos.
- **Tests:** crear → dos llamadas en orden, la segunda con el ID devuelto por la primera; deshacer crear; finalizar → propuesta con el proyecto y todos sus TO-DOs; más de 20 páginas → varias llamadas en el lote; aceptar con argumentos idénticos; rechazar; un borrado fuera de exacto → rechazado.

## 8. Feature 6 — Dashboard base (Coder)

**Archivos:** `frontend/` (Vite + React + TS + Tailwind + Framer Motion), `backend/src/jarvis/api/static.py` (sirve `frontend/dist` con el token, D-058), `.github/workflows/ci.yaml` solo si hace falta ajustar los pasos ya preparados, READMEs.

- **Distribución** (diseño § 8 y wireframe `docs/Wireframe/`): tema oscuro con paneles de vidrio; Acciones a la izquierda, TO-DOs a la derecha, Noticias y Fechas abajo (vacíos con el texto "Available in a later phase"), la esfera al centro y la barra de órdenes debajo (D-021). Barra de cuota abajo ("5h … · weekly …", color por umbral, hora de reinicio). Botones **Refresh** (activo: TO-DOs) y **Daily summary** (deshabilitado hasta la fase 5). Texto de la UI en inglés.
- **Esfera provisional:** 2D con Framer Motion, estados `idle` y `thinking` (los otros dos llegan con la voz en la fase 6).
- **Cliente:** lee el token del `<meta>`; WebSocket con reconexión; estado global simple (React context + reducer); la barra de órdenes hace `POST /command`; muestra la posición en la cola y el texto de la respuesta bajo la esfera.
- **Panel de acciones:** lista de `GET /actions` + eventos `action`; deshacer en las `done`/`accepted` deshacibles; aceptar/rechazar en las `pending`; muestra el motivo cuando falla.
- **Desarrollo:** `npm run dev` con proxy a `127.0.0.1:8765` y el plugin del token; producción: `npm run build` y FastAPI sirve `dist`.
- **Tests (vitest):** reducer de eventos, cliente de WS con un servidor falso, barra de cuota (umbrales), panel de acciones.

## 9. Feature 7 — Panel de TO-DOs y pruebas e2e (Coder)

- **Panel de TO-DOs:** pestañas o columnas Today / Tomorrow; check por TO-DO (pending → in progress → finished, o directo a finished con el check); los atrasados marcados; el proyecto de cada TO-DO; contador "N changes to sync" con botón **Sync**; hora de la última lectura.
- **E2E (Playwright, `run-e2e.ps1 -Phase 2`):** arranca el backend con FakeBrain y cassettes de la fase, abre el dashboard y cubre: marcar un TO-DO → recargar la página → sigue marcado y "1 change to sync" → Sync → el contador vuelve a 0 y el panel de acciones muestra la acción con deshacer; una orden por la barra → respuesta bajo la esfera; Refresh actualiza la hora.
- **`run-e2e.ps1`** deja de ser marcador para la fase 2 (misma interfaz y códigos de salida).

## 10. Feature 8 — Cierre de la fase (Orchestrator + Reviewer)

1. `fuentes-notion.yaml` de staging con la estructura del sandbox (lo escribe el Orchestrator al empezar la feature 4, con los IDs del § 1.2).
2. **Smoke real en staging** (Reviewer bajo 70 % de cuota; si no, el usuario con `SMOKE_MANUAL.md`): Refresh muestra los TO-DOs del sandbox en Hoy/Mañana; marcar uno y sincronizar escribe estado y fecha real en Notion y los gráficos de métricas lo reflejan; crear un proyecto por orden y deshacerlo; finalizar un proyecto y aceptar la propuesta de eliminarlo (aquí se captura la forma del borrado confirmado); una orden que intente escribir fuera del sandbox se rechaza.
3. **Production:** con el OK del usuario, el Orchestrator monta la estructura de D-053 vacía en la raíz `Jarvis` (subpágina `Data` con las dos bases; en la raíz, los gráficos de métricas arriba, cada uno en su plegable, y las vistas enlazadas debajo) y el `fuentes-notion` de production; el usuario agrega un proyecto y un par de TO-DOs reales en Notion, a mano; Refresh en production los muestra (solo lectura) y los gráficos muestran sus métricas.
4. Reporte, `DECISIONS.md` al día, PR `development` → `master` con el OK del usuario, ledger limpio.
5. Se propone **liberar `todos_notion` en production** (D-028): decide el usuario.

---

## 11. Riesgos de esta fase

| Riesgo | Señal | Respuesta |
| --- | --- | --- |
| Haiku no ejecuta bien un lote exacto largo | Llamadas `not_executed` en el smoke del lote | Lotes más cortos (p. ej. 5 llamadas) o una llamada por turno; el filtro ya impide cualquier desvío |
| El servidor MCP en proceso no funciona con la versión fijada del SDK en Windows | Falla el script manual de la feature 3 | Alternativa: rutas HTTP que el frontend llama y la orden de voz pasa por el modelo con una instrucción fija; se registra como decisión |
| La forma de las respuestas cambia | Fallan los lectores con datos reales | Fixtures con las formas reales; el smoke de cada fase las vuelve a comprobar |
| Una base con más de 100 TO-DOs abiertos | `has_more: true` | Paginación con `next_cursor` |
| Sincronizar al cerrar demora el cierre | El proceso tarda en terminar | Timeout corto; lo que no subió queda en la cola y se sube al arrancar |
| Cuota: cada Refresh es un turno con Haiku | La barra de cuota sube con cada Refresh | Lectura solo cuando hace falta (D-057); un solo lote por Refresh |
| El frontend nuevo trae CVEs HIGH/CRITICAL | `trivy-sbom` en rojo | Actualizar o cambiar la dependencia; `.trivyignore` solo como último recurso (D-008) |

## 12. Costo estimado en cuota

| Actividad | Costo |
| --- | --- |
| Coder (Haiku) en las features 2 a 7 | Medio a alto (el frontend es la más larga) |
| Orchestrator (Opus): revisión del filtro y de la procedencia, cierre | Medio |
| Scripts manuales y smoke real | Unas 10 órdenes cortas (Haiku en los lotes, Sonnet en las órdenes libres) |
| Reviewer (Sonnet) | Una corrida al cierre |

Con un uso normal, la fase cabe en tres o cuatro ventanas de 5 h. `HANDOFF.md` cubre los cortes.
