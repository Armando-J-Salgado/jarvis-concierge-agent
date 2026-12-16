# Fase 2 — Dashboard base y TO-DOs · Plan de implementación

Fecha: 2026-12-16 · Estado: borrador para aprobación del usuario · Plan general: `docs/Plans/GENERAL_PLAN.md` § Fase 2 · Decisiones: D-001 a D-052 (+ propuestas D-053 a D-058 de este plan)

**Objetivo de la fase:** el dashboard ya existe y los TO-DOs de Notion funcionan de punta a punta: se ven (Hoy / Mañana), se marcan con un clic o con una orden, se guardan al instante en la cola local y se sincronizan con Notion en lote. Jarvis administra la estructura de proyectos de Notion con deshacer y con confirmación para eliminar.

**Terminada cuando** (del plan general, ajustado a la estructura nueva):
1. Con FakeBrain, Playwright cubre marcar un TO-DO, recargar sin perderlo y sincronizar.
2. En staging, un cambio de estado llega a la base del sandbox con su fecha real (D-003).
3. En staging, crear un proyecto (con su base de TO-DOs) y eliminarlo funciona: crear tiene deshacer y eliminar pasa por una propuesta que el usuario acepta.
4. En production (solo lectura), el panel muestra los TO-DOs reales de hoy y mañana.

---

## 1. Contexto y hallazgos

### 1.1 Respuestas del usuario (grilling de esta fase)

- Autorizó al Orchestrator a usar el conector de Notion para crear el sandbox y capturar la forma real de las respuestas.
- Su Notion actual no está ordenado: **se empieza de cero**, con una página de TO-DOs por proyecto y un dashboard general.
- Sus bases no tienen las 4 fechas de D-002: la estructura nueva las trae de origen.
- **Lecturas de Notion:** solo con Refresh o cuando una orden lo necesita (p. ej. "check what is on the agenda for today", o una orden que cambia TO-DOs). Nunca al abrir el dashboard por sí solo.

### 1.2 Sandbox creado (2026-12-16, por el Orchestrator)

En el workspace personal (un solo workspace conectado, a nombre del usuario):

```
Jarvis Sandbox (página raíz; su ID está en config/staging/sandbox.yaml → notion_root)
└── Projects (base inline: Name, Status Planned/Active/Finished, End (estimated))
    └── Sandbox Project A (fila, Status = Active)
        └── TO-DOs (base inline: Name, Status Pending/In progress/Finished,
                    Start (estimated), Start (actual), End (estimated), End (actual))
            ├── Test task due today            (In progress, fin estimado = hoy)
            ├── Test task due tomorrow         (In progress, inicio real escrito en la captura)
            ├── Test task overdue              (Pending, fin estimado pasado)
            ├── Test task in progress without date
            └── Test task finished             (Finished)
```

### 1.3 Forma real de las respuestas de Notion (capturada; los IDs van como placeholders)

| Herramienta | Forma de la respuesta | Consecuencia |
| --- | --- | --- |
| `notion-create-pages` | `{"pages":[{"id": "<uuid con guiones>", "url": "https://app.notion.com/p/<32hex>?pvs=204", "properties": {...}}]}` | Coincide con lo supuesto. La URL usa **`app.notion.com/p/<id>`**, no `notion.so`. |
| `notion-create-database` | `{"result": "<texto>"}` con `<database url=".../p/<db>">`, `<ancestor-path>` (`<parent-page>`, `<ancestor-N-data-source url="collection://...">`, `<ancestor-N-database>`, `<ancestor-N-page>`) y `<data-source url="collection://<uuid>">` | La base y su **data source tienen IDs distintos**. El `ancestor-path` llega hasta la raíz: sirve para la procedencia. |
| `notion-query-data-sources` (modo `rows`) | `{"results":[{"Name": "...", "Status": "...", "date:<Prop>:start": "YYYY-MM-DD", "date:<Prop>:is_datetime": 0, ..., "url": "https://app.notion.com/p/<32hex>"}], "has_more": false}` | **No hay campo `id`:** el ID de la fila sale de `url`. Las fechas vacías no traen `:start`. El filtro por grupo de estado funciona (`status_is_not` + `is_group: complete`). |
| `notion-update-page` (`update_properties`) | `{"page_id": "<uuid>"}` | No devuelve los valores anteriores: la inversa se arma con lo que el backend ya tenía en caché. |
| `notion-fetch` (página) | `{"metadata":{"type":"page"}, "title", "url", "text": "<page>...<ancestor-path>...<properties>{json}</properties>...", "path": "Jarvis Sandbox / Projects / Sandbox Project A / TO-DOs", ...}` | `ancestor-path` completo. |
| `notion-restore-pages` | `{"results":[{"id", "url", "type": "page", "title"}]}` | |
| `notion-delete-pages` sin `user_confirmed` | error `{"code":"validation_error","message":"Nothing was moved to Trash...","additional_data":{...},"request_id"}` | Forma de los errores del conector. |
| Error de validación | `{"code":"validation_error","message":"...","request_id":"..."}` | `is_connector_error` debe reconocer `code` + `message`. |
| `notion-delete-pages` confirmado | **sin capturar** (el control de permisos de la sesión de desarrollo bloqueó el borrado) | Se captura en la feature 7 con el propio Jarvis en staging. Hasta entonces, el lector falla cerrado. |

Además: el modo `sql` de `notion-query-data-sources` tiene un límite compartido en planes que no son Business; el modo `rows` no tiene ese límite. **Jarvis usa siempre `rows`.**

---

## 2. Decisiones

### 2.1 Propuestas del Orchestrator (para aprobar con este plan)

| ID | Propuesta | Por qué |
| --- | --- | --- |
| D-053 | **Estructura de Notion de Jarvis.** Una página raíz (`Jarvis` en production, `Jarvis Sandbox` en staging) con una base **Projects** (el dashboard general: `Name`, `Status` Planned/Active/Finished, `End (estimated)`). Cada proyecto es una fila de Projects y su página contiene una base inline **TO-DOs** (`Name`, `Status` Pending/In progress/Finished y las 4 fechas de D-002). Jarvis crea los proyectos con esta plantilla fija. | Es lo que pidió el usuario (una página de TO-DOs por proyecto más un dashboard) y una plantilla fija hace que el lector sea determinista. |
| D-054 | **`fuentes-notion` v2 y quién lo escribe.** El archivo registra `root_page_id`, la base Projects (`database_id`, `data_source_id`) y cada base de TO-DOs (`project_page_id`, `database_id`, `data_source_id`, `name`, `status_map`, `dates`). El backend lo escribe **solo** en dos casos: al crear un proyecto por orden del usuario (la orden es la aprobación) y al aceptar la propuesta de eliminar un proyecto. Escritura atómica con copia `.bak`. Cualquier otro cambio sigue siendo manual con aprobación (D-040). | El diseño pide que las bases que Jarvis crea entren solas a `fuentes-notion`, sin romper la regla de "solo con aprobación". |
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

**Pruebas (D-012, D-013):** TDD; todo corre contra el FakeBrain con cassettes construidas con las **formas reales** del § 1.3 (IDs ficticios). Backend: los cuatro verificadores. Frontend: `vitest`, `eslint`, `tsc --noEmit` y `npm run build`. E2E con Playwright por `tools/qa-analysis/run-e2e.ps1 -Phase 2` (local y en el cierre; no en el CI).

**Dependencias nuevas:** frontend `react`, `react-dom`, `typescript`, `vite`, `@vitejs/plugin-react`, `tailwindcss`, `framer-motion`, `vitest`, `@testing-library/react`, `jsdom`, `eslint` (+ config de TS/React), `@playwright/test`. Backend: ninguna nueva salvo lo que traiga el SDK para el servidor MCP en proceso. Todas pasan por el security gate (D-008); el `package-lock.json` se commitea para que Trivy lo escanee.

---

## 4. Feature 2 — Lectores reales de Notion y `fuentes-notion` v2 (Coder)

**Archivos:** `tools/{responses.py, targets.py, provenance.py}`, `config/{schemas.py, loader.py, writer.py}`, `config/examples/fuentes-notion.yaml`, `actions/registry.py` (`is_connector_error`), fixtures `backend/tests/fixtures/notion/*.json` (formas del § 1.3 con IDs ficticios), tests.

- **IDs:** `normalize_notion_id` acepta `https://app.notion.com/p/<32hex>[?...]` además de `notion.so`. Las filas de `query-data-sources` se identifican por su `url`.
- **Procedencia (D-043) con `ancestor-path`:** una respuesta de `create-database`, `create-pages` o `fetch` cuyo `ancestor-path` contiene `notion_root` registra los IDs nuevos (página, base y data source). Las filas de una consulta `rows` a un data source ya observado registran sus IDs (por `url`). Todo lo que no se pueda interpretar no registra nada.
- **Errores del conector:** `is_connector_error` reconoce `{"code", "message"}` además de `isError` y `error`.
- **`fuentes-notion` v2** (D-054): `root_page_id`, `projects: {database_id, data_source_id, status_map}`, `todo_databases: [{project_page_id, database_id, data_source_id, name, status_map, dates}]`. Archivo ausente → vacío válido. `writer.py`: `add_todo_database(...)` y `remove_todo_database(project_page_id)`, escritura atómica (temporal + rename) con `.bak`; nunca toca otros archivos.
- **Tests:** cada lector con su fixture real; una URL `app.notion.com`; procedencia dentro y fuera del sandbox (un `ancestor-path` sin la raíz no registra nada); respuesta malformada → nada; el escritor conserva el resto del archivo, valida contra el esquema antes de escribir y deja `.bak`.

## 5. Feature 3 — Llamadas exactas en lote y herramientas locales (Coder; el Orchestrator revisa el filtro)

**Archivos:** `brain/{base.py, sdk.py, fake.py, hooks.py}`, `tools/{filter.py, catalog.py, names.py}`, `brain/local_tools.py` (servidor MCP en proceso), tests.

- **Exact batch (D-055):** `BrainRequest.exact_calls: list[ToolCall]` (la forma de una sola llamada se mantiene como lista de uno). El filtro lleva la cuenta: cada llamada autorizada pasa una vez; una repetida o distinta se rechaza con `rule="context"`. `SdkBrain` arma una instrucción fija que enumera las llamadas en orden; modelo `haiku`. Un `ExactCollector` recibe `(call, response)` de cada `PostToolUse` (lecturas incluidas) y el llamador obtiene la lista de respuestas en orden; las llamadas que no llegaron quedan como `not_executed`.
- **Herramientas locales (D-056):** servidor MCP en proceso del SDK, nombre `jarvis`. Cada herramienta es una función async del backend con un esquema de entrada fijo; las implementa la feature 4 y 5 (aquí solo el registro, el catálogo y el cableado, con implementaciones de prueba). Entran al catálogo como `Kind.READ` (`todos_list`) o `Kind.WRITE` local (`todo_set_status`, `project_create`, `project_finish`, `todos_refresh`), con el destino que corresponda; pasan por el filtro igual que todo (D-041). `tools` del SDK incluye `mcp__jarvis__*`.
- **FakeBrain:** soporta `exact_calls` (sin cassette, emite cada llamada con la respuesta de `exact.yaml` o de un mapa por nombre de herramienta) y las herramientas locales en cassettes.
- **Script manual** `backend/scripts/exact_batch_smoke.py` (no va en CI): en staging, una lectura exacta en lote de 2 data sources del sandbox con Haiku; imprime solo nombres, decisiones y cuántas filas devolvió cada una. Lo corre el Coder y pega la salida.
- **Tests:** lote de 3 lecturas en orden; una llamada repetida → rechazada; una llamada fuera de la lista → rechazada; una que no se ejecuta → `not_executed`; las prohibiciones y el perfil siguen aplicando dentro del lote; una herramienta local no catalogada → rechazada.

## 6. Feature 4 — TO-DOs: lectura, caché, cola local y sincronización (Coder)

**Archivos:** `todos/{model.py, parse.py, views.py, service.py, sync.py}`, `api/routes.py` (rutas nuevas), `events/schema.py` (payload del panel), tests.

- **Modelo:** `Todo(id, database_id, project, name, status: pending|in_progress|finished, start_estimated, start_actual, end_estimated, end_actual, url)`. `parse.py` convierte una fila `rows` con el `status_map` y las `dates` de su base; una fila que no se puede interpretar se descarta y se cuenta (sin loguear contenido).
- **Vistas (`views.py`, puro):** `today(todos, now)` = fin estimado ≤ hoy (atrasados marcados) + `in_progress` sin fecha; `tomorrow(todos, now)` = fin estimado = mañana; nunca `finished`. La zona horaria es la local (inyectable en tests).
- **Refresh:** `TodosService.refresh(database_ids=None)` arma un lote exacto de `query-data-sources` (`rows`, filtro `status_is_not` grupo `complete`, `limit 100`, paginando con `next_cursor` si `has_more`) sobre las bases de `fuentes-notion`, lo corre por la cola de órdenes (D-048) y guarda el resultado en `cache` (`todos:<database_id>` con la hora). Emite `panel` `{panel: "todos", data: {today, tomorrow, updated_at, pending_sync}}`.
- **Cola local (diseño § 9.4, D-003):** `set_status(todo_id, status)` guarda en `queue` (un cambio por TO-DO: el último gana; volver al estado original lo cancela), actualiza la caché al instante y emite el panel. `sync()` arma un lote exacto de `notion-update-page` con `Status` y la fecha real que toca (`Start (actual)` = hoy al pasar a `in_progress` si estaba vacía; `End (actual)` = hoy al pasar a `finished`). Cada cambio subido queda como acción `done` con su inversa (los valores previos de la caché). Los fallidos quedan `failed` en la cola y se reintentan en la siguiente sincronización.
- **Cuándo:** sincroniza al pedirlo (`POST /todos/sync`), al cerrar la app (lifespan, con timeout) y al arrancar si hay pendientes. Refresh automático tras una orden que escribió en una base registrada (D-057).
- **Herramientas locales:** `todos_list` (devuelve hoy y mañana desde la caché, en texto breve para el modelo), `todo_set_status`, `todos_refresh`.
- **Rutas:** `GET /todos` (caché + `pending_sync`), `POST /todos/refresh`, `POST /todos/{id}/status {status}`, `POST /todos/sync`. Todas con token; las que llaman al cerebro pasan por la cola.
- **Tests:** vistas con los 5 casos del sandbox (hoy, mañana, atrasado, en curso sin fecha, terminado oculto) y bordes de medianoche; parseo con la fixture real; la cola coalesce y cancela; la sincronización escribe la fecha real correcta y no la pisa si ya existe; un fallo parcial deja los demás subidos; el panel se emite tras cada cambio.

## 7. Feature 5 — Proyectos de Notion (Coder)

**Archivos:** `todos/projects.py`, `actions/` (propuesta nueva), `backend/runtime/plugin/skills/todos/SKILL.md`, tests.

- **Crear (`project_create(name, end_estimated?)`):** lote exacto de dos pasos: fila en Projects (`create-pages`) y base TO-DOs inline en esa página (`create-database` con la plantilla de D-053). Registra la base en `fuentes-notion` (D-054). Deshacer = enviar la fila del proyecto a la papelera (`notion-delete-pages` en exacto, ya catalogado con inversa de restaurar) y quitarla de `fuentes-notion`.
- **Finalizar (`project_finish(project)`):** cambia el `Status` del proyecto a `Finished` (acción con deshacer) y crea la **propuesta** "Delete the TO-DOs of <project>" (D-037: borrar páginas o bases solo en exacto). Aceptar → `notion-delete-databases` exacto y `remove_todo_database`. Rechazar → la base queda.
- **Editar:** renombrar un proyecto o un TO-DO y cambiar fechas estimadas pasan por el modelo con las herramientas normales (`update-page`, con deshacer cuando hay valores previos en caché).
- **Skill `todos`** (en inglés, D-051): cómo responder "qué tengo hoy" con `todos_list`, cuándo pedir `todos_refresh`, que los cambios de estado van por `todo_set_status` (nunca `update-page` directo sobre un TO-DO), y cómo crear o finalizar proyectos.
- **Tests:** crear → dos llamadas en orden y `fuentes-notion` actualizado; deshacer crear; finalizar → propuesta; aceptar con argumentos idénticos; rechazar; un borrado fuera de exacto → rechazado.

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

1. `fuentes-notion.yaml` de staging con la estructura del sandbox (lo escribe el Orchestrator o el propio Jarvis al crear un proyecto).
2. **Smoke real en staging** (Reviewer bajo 70 % de cuota; si no, el usuario con `SMOKE_MANUAL.md`): Refresh muestra los TO-DOs del sandbox en Hoy/Mañana; marcar uno y sincronizar escribe estado y fecha real en Notion; crear un proyecto por orden y deshacerlo; finalizar un proyecto y aceptar la propuesta de eliminar su base (aquí se captura la forma del borrado confirmado); una orden que intente escribir fuera del sandbox se rechaza.
3. **Production:** con el OK del usuario, el Orchestrator crea la raíz `Jarvis` y la base Projects vacías (estructura de D-053) y el `fuentes-notion` de production; el usuario agrega un proyecto y un par de TO-DOs reales (en Notion, a mano); Refresh en production los muestra (solo lectura).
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
