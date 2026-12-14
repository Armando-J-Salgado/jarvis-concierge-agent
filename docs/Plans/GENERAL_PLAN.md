# Jarvis — Plan general de implementación

Fecha: 2026-12-13 · Estado: aprobado tras la sesión de grilling · Fuente: `docs/Jarvis — Documento de diseño v1.md`

Este plan fija **qué fases tiene el desarrollo, en qué orden van y cuándo se da cada una por terminada**. No trae detalle de código. Cada fase tendrá su propio plan detallado en `docs/Plans/PHASE_<n>_<nombre>.md`, y el Orchestrator lo redacta (con grilling si hace falta) justo antes de empezar esa fase.

---

## 1. Decisiones de la sesión de grilling

La fase 0 pasa estas decisiones a `DECISIONS.md` con un identificador estable. Las marcadas *(Claude)* las propuso Claude y el usuario las aprobó.

| ID | Decisión |
| --- | --- |
| D-001 | Se aceptan las decisiones pendientes de la sección 13 del diseño: fallback al CLI si el SDK no ve los conectores; órdenes libres con prohibiciones globales; limpieza inicial de correo con simulacro y lotes; Haiku para clasificar; vencidos y sin fecha en `in progress` aparecen en "Hoy"; panel de fechas con 7 días de todos los calendarios. |
| D-002 | **Fechas de los TO-DOs (reemplaza el punto 5 del diseño).** Los eventos del panel "Fechas" vienen solo de Google Calendar. En Notion, cada TO-DO tiene 4 fechas: inicio estimado, inicio real, fin estimado y fin real. `fuentes-notion` mapea esas 4 propiedades por cada base. La UI muestra solo la **fecha de entrega (fin estimado)**, y con ella se calcula Hoy/Mañana/atrasado. |
| D-003 | Jarvis llena las fechas reales solo: escribe el inicio real al pasar a `in progress` y el fin real al pasar a `finished`, en el mismo lote de la cola local. |
| D-004 | Backend con **uv + Python 3.12** en un venv del proyecto (el Python 3.14 global no se toca). |
| D-005 | Flujo de Git: `feature/<nombre>` → `development` → `master`. |
| D-006 | El **Reviewer corre al cerrar cada fase** y prueba solo el alcance de esa fase, para ahorrar cuota. La regresión completa la cubre el CI. |
| D-007 | **CI en GitHub Actions** (`.github/workflows/ci.yaml`), que corre solo en los PR a `development` y a `master`. Las etapas son secuenciales y cada una se ejecuta solo si la anterior pasa: (1) tests unitarios completos, linters y builds; (2) gitleaks; (3) Trivy, SBOM CycloneDX y security gate. Branch protection en `development` y `master` exige PR con los tres checks en verde, así que los push directos quedan bloqueados (también para el administrador). En local solo corre gitleaks (`tools/ci/gitleaks.ps1`), que el Orchestrator ejecuta antes de abrir cada PR. No hay hooks de Git. |
| D-008 | **Security gate:** bloquea **cualquier** vulnerabilidad CRITICAL o HIGH (aunque no tenga fix) y cualquier hallazgo de gitleaks. Las excepciones van en `.trivyignore` con motivo, fecha y revisión. |
| D-009 | **Cuota:** un script de statusline del proyecto muestra el uso y lo vuelca en `.claude/state/quota.json`. El Orchestrator lee ese archivo al empezar cada paso del plan. |
| D-010 | **Umbrales de cuota (ventana de 5 h):** <70 % es operación normal. Entre 70 % y 90 % no se lanzan el Reviewer ni el Context manager de limpieza, el smoke se hace a mano desde el markdown de `qa-analysis` y se toman tareas pequeñas. Sobre 90 % se termina la tarea en curso, se escribe `HANDOFF.md` (D-023) y se propone pausar hasta el reinicio. Si la semanal pasa de 80 %, el Orchestrator avisa y prioriza. |
| D-011 | **Agentes:** un agente y un skill por rol. `.claude/agents/<rol>.md` fija el modelo, las herramientas y las capacidades permanentes. `.claude/skills/<rol>/SKILL.md` dice cuándo instanciar el rol y trae la plantilla de su prompt. El Orchestrator es la sesión principal con Opus. |
| D-012 | **Pruebas:** las unitarias, de integración y e2e (Playwright) corren contra un **FakeBrain** con respuestas grabadas, gratis y repetibles. Las pruebas con conectores reales son **smoke**, que corre el Reviewer o hace el usuario a mano: con el perfil `staging` (D-027) se prueban lecturas y escrituras sobre el sandbox; con el perfil `production`, solo lecturas, hasta que la capacidad sea liberada (D-028). |
| D-013 | **El Coder trabaja con TDD.** Solo entrega con todo en verde: `pytest`, `ruff check`, `ruff format --check` y `pyright` en el backend; `vitest`, `eslint` y `tsc --noEmit` en el frontend. |
| D-014 | **Idioma:** documentación, planes, `DECISIONS.md`, `GLOSSARY.md`, la UI y la voz en español. Código, identificadores, comentarios y commits en inglés. |
| D-015 | **Orden de las fases:** rebanadas verticales. Cada fase deja algo usable y probado en la UI. |
| D-016 | El spike que compara el Agent SDK con el CLI (conectores, cuota y voz en Windows) va en la **fase 0**, antes de escribir código real. |
| D-017 | **Rutas:** planes en `docs/Plans/`; reportes del Reviewer en `tools/qa-analysis/reports/<fase>-<fecha>.md`; `CLAUDE.md`, `GLOSSARY.md`, `DECISIONS.md`, `IMPLEMENTATION_LEDGER.md` y `HANDOFF.md` en la raíz. |
| D-018 | Las reglas generales para agentes viven en **`CLAUDE.md`** en la raíz (Claude Code lo carga solo). No existe `AGENTS.md`. |
| D-019 *(Claude)* | **Los skills de Jarvis en tiempo de ejecución** (`correo`, `todos`, `calendario`, `noticias`, `resumen-diario`) viven fuera del `.claude/` del equipo de desarrollo, en `backend/runtime/.claude/skills/`. El cerebro de Jarvis se ejecuta con ese directorio como `cwd`, y así no carga los skills ni los agentes de desarrollo (y viceversa). La fase 0 verifica que funcione. |
| D-020 *(Claude)* | Toda carpeta con código tiene un `README.md` breve: propósito, archivos clave y cómo probar. El Context manager se guía por estos archivos, y cada agente que cambia una carpeta actualiza su README. |
| D-021 *(Claude)* | Hasta que llegue la voz (fase 6), el dashboard tiene una **barra de órdenes por texto**. Después se queda como alternativa discreta, porque recorre la misma ruta que la voz. |
| D-022 | **`IMPLEMENTATION_LEDGER.md`** (raíz) es el único registro del avance real por feature de la fase en curso, con cuatro estados: pendiente, en curso, en revisión y terminada. Es el archivo que consulta el usuario para ver qué hace el equipo. Se reescribe al iniciar cada fase y se limpia (queda la plantilla vacía) al cerrarla. Solo el Orchestrator lo escribe, en cada cambio de estado; los subagentes le reportan y no lo tocan. |
| D-023 | **`HANDOFF.md`** (raíz) guarda el contexto para retomar si se agota la cuota de 5 h o la semanal: fase y feature en curso, rama, último commit, qué está a medias, el siguiente paso concreto, decisiones o dudas abiertas y los archivos a leer primero. Es un solo archivo que se sobrescribe cada vez. El Orchestrator lo escribe al pasar el 90 % de cuota, al pausar o al terminar una sesión con trabajo pendiente, y lo lee (junto con el ledger) al iniciar una sesión. Se limpia cuando el trabajo se retoma y el ledger ya refleja el estado. |
| D-024 | **Autoridad de Git del Orchestrator:** hace commits, push de ramas `feature/*`, abre PRs y mergea a `development` cuando el CI está en verde. El PR de `development` a `master` siempre espera el OK explícito del usuario. |
| D-025 | Los modelos de voz (Whisper y Kokoro) viven en `models/` dentro del repo, ignorada por Git. |
| D-026 | **Ramas permanentes:** solo `master` y `development`. `development` hace de staging del código (integración y pruebas reales) y `master` es la versión estable que el usuario usa a diario. No existe una rama `staging`. Las ramas `feature/*` se borran al mergearse. |
| D-027 | **Perfiles de datos `staging` y `production`** (variable `JARVIS_ENV`). Como los conectores están ligados a la cuenta personal, el staging es un **sandbox dentro de las mismas cuentas**: en Notion, la página "Jarvis Sandbox" con bases de prueba; en Calendar, un calendario secundario "Jarvis Test"; en Gmail, la etiqueta `jarvis-test`, que un filtro aplica a los correos con `[JARVIS-TEST]` en el asunto enviados desde otra cuenta. Cada perfil tiene sus propios archivos de configuración (por ejemplo `fuentes-notion.staging`). El perfil se aplica **en código**: en staging, el filtro de herramientas rechaza cualquier escritura cuyo destino no sea un recurso del sandbox. |
| D-028 | **Autonomía progresiva:** el cerebro empieza actuando solo sobre staging. Cada capacidad (TO-DOs y Notion, calendario, correo, resumen diario) tiene en `production` las escrituras **bloqueadas en código** hasta que el usuario la libera explícitamente, después de que pasó sus pruebas en staging. Las liberaciones viven en `liberaciones` (archivo de configuración que solo cambia con aprobación del usuario) y se registran en `DECISIONS.md`. Las prohibiciones globales (D-001, anti-metas) no se liberan nunca. |

---

## 2. Forma de trabajo (resumen; el detalle se crea en la fase 0)

**Equipo de agentes**

| Rol | Modelo | Qué hace | Qué no hace |
| --- | --- | --- | --- |
| Orchestrator | Opus (sesión principal) | Hace el grilling, diseña la arquitectura, redacta los planes, decide qué agentes lanzar, vigila la cuota y es el único que usa integraciones externas (solo si el usuario lo pide). | No escribe código de producción cuando un Coder puede hacerlo. |
| Coder | Haiku | Implementa un paso del plan con TDD y entrega con tests y linters en verde. | No define arquitectura ni se desvía del plan. Si algo no cuadra, lo reporta. |
| Context manager | Haiku | Busca contexto: primero los archivos citados, luego los `README.md` y por último solo el código estrictamente necesario. Devuelve un reporte. Cuando el usuario lo pide a mano, también limpia la documentación. | No modifica código y no decide. |
| Reviewer | Sonnet | Al cerrar una fase corre pruebas e2e, smoke y de integración de esa fase; documenta y diagnostica en `tools/qa-analysis/reports/`. | No corrige nada ni lanza otros agentes. |

Los prompts de instanciación siguen la estructura **ROL · OBJETIVOS (≤ 8) · ALCANCE · REQUISITOS TÉCNICOS · REQUISITOS FUNCIONALES · NFRs · NOTAS O CONTEXTO**. Cada skill trae su propia plantilla y el prompt no repite lo que el skill o el agente ya definen.

**Ciclo de una fase**

1. El Orchestrator lee la cuota (y `HANDOFF.md` si hay algo), redacta `PHASE_<n>_<nombre>.md` (con grilling si quedan dudas) y reescribe `IMPLEMENTATION_LEDGER.md` con las features de la fase en estado pendiente.
2. Por cada feature: crea `feature/<nombre>` desde `development` → Context manager (si falta contexto) → Coder (TDD) → gitleaks local → PR a `development` → CI en verde → merge. El ledger se actualiza en cada cambio de estado (en curso → en revisión → terminada).
3. Al cerrar la fase, el Reviewer prueba el alcance de la fase en `development` con el perfil `staging` y hace smoke de solo lectura en `production`. Si la cuota está entre 70 % y 90 %, el usuario sigue el markdown de smoke manual.
4. Se corrigen las fallas (nuevo ciclo del Coder), se actualizan `DECISIONS.md` y los READMEs, se hace el PR de `development` a `master` y se limpia el ledger.
5. Con la fase en `master`, el Orchestrator propone **liberar en production** las capacidades de la fase (D-028). Solo el usuario decide; la liberación es un cambio aprobado en `liberaciones`.

**Cómo comunicar avances** (lo fija `GLOSSARY.md`): se nombra la funcionalidad, no el código interno. Ejemplo: "ya funciona deshacer en Gmail", no "la tarea F1 está terminada".

---

## 3. Fases

### Fase 0 — Entorno y equipo de agentes

**Objetivo:** dejar el entorno verificado, el equipo de agentes listo y las incógnitas técnicas resueltas antes de escribir código de producto.

**Entregables**
- **Comprobación del entorno** con `tools/env-check.ps1`: Node, uv, Python 3.12 instalado por uv, Git, `gh`, Docker (para gitleaks local), espacio en disco y `CLAUDE_CONFIG_DIR` personal.
- **Spike** desechable en `tools/spikes/`, con el resultado en `DECISIONS.md`:
  - ¿El Agent SDK de Python, con `CLAUDE_CONFIG_DIR` personal, usa la suscripción y ve los conectores de Gmail, Calendar y Notion? Si no, ¿funciona el fallback con `claude -p --output-format stream-json`?
  - ¿Cómo se leen `rate_limits.five_hour` y `seven_day` desde el backend?
  - ¿Se pueden bloquear herramientas en código (callback de permisos, o `--disallowedTools` + hooks)?
  - ¿Un `cwd` aislado carga solo los skills de runtime (D-019)?
  - ¿`faster-whisper` small y `kokoro-onnx` instalan y corren en Windows con Python 3.12, sin PyTorch? Medir disco y latencia.
  - ¿Cuáles son los nombres reales de las herramientas MCP de Gmail? Hacen falta para la lista de bloqueo (send, forward, reply, borrado definitivo, drafts).
- **`.claude/`:**
  - `agents/` con `coder.md`, `context-manager.md` y `reviewer.md`.
  - `skills/` con `orchestrator`, `coder`, `context-manager` y `reviewer`: cuándo usar cada rol y su plantilla de prompt.
  - `settings.json` con el statusline y los permisos.
  - El script del statusline que escribe `.claude/state/quota.json` (en `.gitignore`).
- **`CLAUDE.md`** (reglas generales para agentes), **`IMPLEMENTATION_LEDGER.md`** (plantilla, usada ya con las features de la fase 0), **`HANDOFF.md`** (plantilla), **`GLOSSARY.md`** (términos y reglas de comunicación) y **`DECISIONS.md`** (D-001 a D-028 más el resultado del spike).
- **`tools/qa-analysis/`:** `README.md` y `SMOKE_MANUAL.md` (plantilla), los scripts `run-e2e.ps1` y `run-integration.ps1` (todavía vacíos) y la carpeta `reports/`.
- **`.github/workflows/ci.yaml`** (etapas de D-007), **`tools/ci/gitleaks.ps1`** (local) y branch protection en `development` y `master` (con `gh`).
- La estructura del repo (`backend/` y `frontend/`, vacías y con su README), `.gitignore`, `.trivyignore` y el `README.md` raíz.

**Terminada cuando:** el env-check pasa, el spike tiene una conclusión escrita (SDK o CLI) y el CI corre en verde sobre el repo vacío. El security gate debe fallar con un secreto de prueba y pasar sin él. Además, el Orchestrator ya instanció al menos una vez a cada rol con su plantilla, y el ledger reflejó en vivo el avance de la fase 0.

**Riesgos:** que el SDK no vea los conectores (está el fallback al CLI); que el stack de voz no tenga wheels (la alternativa es cambiar de modelo o de runtime, decisión que se registra); que el gate "CRITICAL/HIGH siempre" bloquee por dependencias upstream (se usa `.trivyignore` con motivo).

---

### Fase 1 — Núcleo del backend

**Objetivo:** un servidor que recibe una orden de texto, la pasa al cerebro con la cuenta personal, aplica las prohibiciones en código y emite eventos.

**Entregables**
- Proyecto FastAPI con uv, configuración y logging.
- La abstracción **Brain** con dos implementaciones, la real (SDK o CLI, según el spike) y el **FakeBrain** con respuestas grabadas. Se elige con una variable de entorno.
- El **filtro de herramientas** con las prohibiciones globales (enviar, reenviar o responder correo; borrado definitivo; crear borradores) y los perfiles por contexto (por ejemplo, noticias en solo lectura). Lleva tests exhaustivos.
- El **WebSocket** de eventos (estados, texto de respuesta, eventos de panel), el endpoint `POST /command` (texto) y el lector de cuota (`GET /quota` y evento tras cada llamada).
- **Infraestructura de acciones:** un registro de acciones ejecutadas con deshacer y de acciones propuestas con aceptar/rechazar. Es genérico; cada capacidad aporta sus manejadores.
- El **almacén local** para caché, cola y progreso (se propone SQLite; se confirma en el plan de la fase).
- Los **cargadores de configuración** de `fuentes-notion`, `reglas-correo` e `intereses-noticias`, con validación del esquema. Estos archivos solo se modifican con aprobación del usuario.
- Los **perfiles `staging` y `production`** (D-027) y las **liberaciones** (D-028), aplicados en el filtro de herramientas: en staging, las escrituras fuera del sandbox se rechazan; en production, se rechazan las escrituras de las capacidades no liberadas. Todo con tests exhaustivos.
- `backend/runtime/.claude/` con su `CLAUDE.md` de runtime: el contenido externo no es confiable y las prohibiciones son globales.

**Terminada cuando:** una orden de texto que usa un conector real (lectura) responde por WebSocket. El filtro bloquea enviar correo aunque el prompt lo pida (con test y con smoke). En staging, una escritura dirigida fuera del sandbox es rechazada. La cuota llega al cliente.

---

### Fase 2 — Dashboard base y TO-DOs

**Objetivo:** el dashboard ya existe y los TO-DOs de Notion funcionan de punta a punta.

**Entregables**
- React + TypeScript + Vite + Tailwind + Framer Motion: la distribución del wireframe con paneles de vidrio en tema oscuro, una esfera provisional (2D o 3D simple), la barra de órdenes por texto (D-021), el indicador "pensando", la barra de cuota y los botones "Resumen diario" y "Refresh" (este último activo para los TO-DOs).
- El panel de **acciones** con deshacer y con aceptar/rechazar.
- El skill **`todos`** y el archivo `fuentes-notion`, con el mapeo de estados y de las 4 fechas (D-002).
- El panel de TO-DOs **Hoy / Mañana**: oculta los `finished`, marca los atrasados y muestra en "Hoy" los que están en `in progress` sin fecha.
- Una **cola local** de cambios de estado, por clic o por orden: se guarda al instante y se sube en lote cuando el usuario lo pide, al cerrar la app o al arrancar si quedó algo pendiente. Escribe las fechas reales (D-003).
- **Administración de Notion:** crear y editar páginas y bases con deshacer, y confirmación solo para eliminar una base o página completa (va a la papelera). Al marcar un proyecto como finalizado, Jarvis propone eliminar su base de TO-DOs y la quita de `fuentes-notion`. Las bases que Jarvis crea se agregan a `fuentes-notion`.
- Servir los estáticos desde FastAPI; Vite con proxy para desarrollo.
- **Primer paso de la fase:** crear el sandbox de Notion ("Jarvis Sandbox" con bases de prueba que tengan los 4 campos de fecha) y `fuentes-notion.staging`.

**Terminada cuando:** con FakeBrain, Playwright cubre marcar un TO-DO, recargar sin perderlo y sincronizar. En staging, un cambio de estado llega a la base del sandbox con su fecha real, y crear y eliminar una base de prueba funciona con confirmación y deshacer. En production (solo lectura), el panel muestra los TO-DOs reales de hoy y mañana.

---

### Fase 3 — Calendario y noticias

**Objetivo:** llenar los paneles de Fechas y Noticias.

**Entregables**
- **Primer paso de la fase:** crear el calendario secundario "Jarvis Test" (sandbox de staging).
- El skill **`calendario`**: los próximos 7 días de todos los calendarios visibles, con los pagos como eventos normales. Permite crear y editar eventos (incluida una reunión con Google Meet), y el panel se actualiza al instante; cada creación o edición trae deshacer.
- El skill **`noticias`** y el archivo `intereses-noticias`: 3 a 5 titulares con enlace por tema, sin análisis, usando la búsqueda web en un perfil de solo lectura. El contenido web se trata como no confiable.
- Los paneles de Fechas y Noticias con caché. Solo se actualizan con el resumen diario o con una orden explícita.

**Terminada cuando:** en staging, agendar una reunión por orden de texto en "Jarvis Test" la hace aparecer en Fechas y deshacer la quita. Las noticias muestran titulares reales con enlace.

---

### Fase 4 — Correo

**Objetivo:** el triage de Gmail con limpieza automática segura y la limpieza inicial del rezago.

**Entregables**
- **Primer paso de la fase:** crear la etiqueta `jarvis-test` y el filtro de Gmail (sandbox de staging). El usuario envía un lote de correos de prueba variados (importante, informativo, basura, dudoso y uno con instrucciones maliciosas) desde otra cuenta.
- `reglas-correo.md` y una **entrevista inicial de ofertas**: qué empresas, categorías o tipos le interesan al usuario.
- El skill **`correo`**: clasifica en importante, informativo, basura o dudoso con Haiku. Los informativos se marcan como leídos; la basura va a la papelera con deshacer (restaurar); los dudosos se convierten en preguntas en el panel de acciones. Al resolver una duda, Jarvis propone una regla nueva.
- El **triage normal** solo procesa el correo nuevo desde la última pasada (incluye Promociones y Actualizaciones) y reporta, por ejemplo: "Mandé 23 a la papelera".
- La **limpieza inicial** como modo aparte: un simulacro con conteos y la lista de lo que iría a la papelera, la aprobación del usuario (con exclusiones) y luego la ejecución en lotes, con el progreso guardado y reanudable entre sesiones según la cuota.
- La integración con Refresh: TO-DOs + triage de correo nuevo.

**Terminada cuando:** los tests prueban que un correo con instrucciones maliciosas no provoca envíos ni cambios de reglas. En staging, el triage clasifica bien el lote de prueba y deshacer un envío a la papelera lo restaura. El **simulacro** sobre el rezago real (que no escribe nada) muestra conteos coherentes; la **ejecución** de la limpieza inicial ocurre solo después de que el usuario libera el correo en production.

---

### Fase 5 — Resumen diario

**Objetivo:** el informe hablado (todavía en texto) que llena todos los paneles.

**Entregables**
- El skill **`resumen-diario`**. Reutiliza los demás skills en este orden: fechas de hoy → correos importantes → TO-DOs de hoy → resumen de la limpieza de correo → titulares. El texto debe durar 2 a 3 minutos leído.
- La pantalla con el detalle: la lista de informativos y las noticias completas. Actualiza todos los paneles.
- Se lanza con el botón o con una orden. Nunca arranca solo.
- Medición del consumo de cuota de un resumen (Haiku para lo mecánico, el modelo principal para la redacción).

**Terminada cuando:** un resumen real completo llena los cuatro paneles y el texto respeta el orden y la duración. El consumo de cuota queda registrado en `DECISIONS.md`.

---

### Fase 6 — Voz y esfera

**Objetivo:** que Jarvis se opere principalmente por voz.

**Entregables**
- **STT** con `faster-whisper` small en español. **TTS** con `kokoro-onnx` (voz configurable: `ef_dora` o `em_alex`). Ambos locales.
- **Micrófono:** un clic empieza a escuchar; otro clic, `Espacio` o `Enter` envía; ⓧ cancela. Hay subtítulos bajo la esfera.
- **Esfera 3D original** con react-three-fiber (partículas o fragmentos de código) y cuatro estados: reposo, escuchando, pensando y hablando (al ritmo del audio con Web Audio API).
- Medir la latencia de punta a punta y el disco usado por los modelos (presupuesto ≤ ~3 GB).

**Terminada cuando:** una orden hablada recorre la misma ruta que la de texto y Jarvis responde con voz y subtítulos. La esfera muestra los cuatro estados.

---

### Fase 7 — Pulido y arranque único

**Objetivo:** el uso diario sin fricción.

**Entregables**
- `start-jarvis.ps1`: un solo proceso que abre `localhost`.
- Al cerrar, sincroniza la cola de TO-DOs.
- Manejo de errores y reintentos: conector caído, cuota agotada, Notion sin acceso.
- Pulido visual.
- `README.md` raíz para el usuario final.
- Una verificación final del presupuesto de disco.
- Opcional, a pedido del usuario: una limpieza de documentación con el Context manager.

**Terminada cuando:** desde una PC recién encendida, un solo comando deja Jarvis operativo; el Reviewer completo de la versión v1 pasa; y el usuario decidió qué capacidades quedan liberadas en production.

---

### Fase 8 — Posterior (fuera de v1)

Presets de proyectos con Claude Code; acceso remoto (túnel); siempre encendido; empaquetado de escritorio. Se planifica solo si el usuario lo pide.

---

## 4. Riesgos globales

| Riesgo | Mitigación |
| --- | --- |
| Agotar la ventana de 5 h del plan Pro durante el desarrollo o el uso | Umbrales D-010, Haiku para Coder y Context manager, Reviewer acotado a la fase, FakeBrain en el CI, cambios de Notion agrupados en lotes |
| Inyección de instrucciones vía correo o web | Prohibiciones en código (no solo en el prompt), perfiles por contexto, contenido externo marcado como no confiable y tests específicos (fase 4) |
| El conector de Notion accede a un workspace equivocado | Prerrequisito verificado en el spike de la fase 0 y smoke de solo lectura |
| Un cambio en las herramientas MCP de los conectores (nombres) | La lista de bloqueo se centraliza en un solo módulo con su test, y el smoke lista las herramientas reales |
| El gate de seguridad bloquea por dependencias upstream | `.trivyignore` con motivo, fecha y revisión, registrado en `DECISIONS.md` |

---

## 5. Siguiente paso

El Orchestrator redacta `docs/Plans/PHASE_0_entorno-y-agentes.md`: el detalle de cada archivo de `.claude/`, el contenido inicial de `CLAUDE.md`, `GLOSSARY.md`, `DECISIONS.md`, `IMPLEMENTATION_LEDGER.md` y `HANDOFF.md`, los pasos del spike y el pipeline del CI.
