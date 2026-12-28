# Decisiones

Este archivo registra las decisiones importantes que guían el desarrollo de Jarvis. Una decisión nueva toma el siguiente ID libre. Una decisión no se borra: si cambia, se marca `reemplazada por D-xxx` y se agrega la nueva.

**Formato de cada entrada**

```
### D-xxx · Título corto
Fecha · Decidió: usuario | Claude (aprobado por el usuario) | resultado de spike · Estado: vigente | reemplazada por D-xxx
- Contexto: por qué hizo falta decidir (1–2 líneas).
- Decisión: qué se decidió.
```

Fuentes: [documento de diseño](docs/Jarvis%20—%20Documento%20de%20diseño%20v1.md) · [plan general](docs/Plans/GENERAL_PLAN.md).

---

## Producto

### D-001 · Decisiones pendientes del diseño, aceptadas
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Contexto: la sección 13 del diseño dejó siete decisiones de Claude por confirmar.
- Decisión: se aceptan seis de las siete: fallback al CLI si el Agent SDK no ve los conectores; órdenes libres con **prohibiciones globales** (en ningún contexto se envía, reenvía ni responde correo, ni se borra de forma definitiva); limpieza inicial de correo con simulacro y lotes; Haiku para clasificar; los vencidos y los `in progress` sin fecha aparecen en "Hoy"; el panel de fechas muestra 7 días de todos los calendarios. La séptima (la propiedad de fecha en `fuentes-notion`) la reemplaza D-002.

### D-002 · Fechas de los TO-DOs
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: la frase del diseño sobre "la propiedad de fecha" mezclaba los eventos del calendario con las fechas de Notion.
- Decisión: los eventos del panel "Fechas" vienen **solo de Google Calendar**. En Notion, cada TO-DO tiene **4 fechas**: inicio estimado, inicio real, fin estimado y fin real. `fuentes-notion` mapea esas 4 propiedades por cada base. La UI muestra solo la **fecha de entrega (fin estimado)**, y con ella se calcula Hoy, Mañana y atrasado.

### D-003 · Jarvis llena las fechas reales
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: hacía falta definir quién escribe el inicio real y el fin real.
- Decisión: Jarvis escribe el inicio real al pasar un TO-DO a `in progress` y el fin real al pasar a `finished`, en el mismo lote de la cola local.

### D-021 · Barra de órdenes por texto
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Contexto: la voz llega en la fase 6, pero el dashboard se usa desde la fase 2.
- Decisión: el dashboard tiene una barra de órdenes por texto. Cuando llega la voz se queda como alternativa discreta, porque recorre la misma ruta que la voz.

## Arquitectura y entorno

### D-004 · uv y Python 3.12
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: el Python global es 3.14 y el stack de voz (onnxruntime, ctranslate2) puede no tener wheels para esa versión.
- Decisión: el backend usa **uv** con **Python 3.12** en un venv del proyecto. El Python 3.14 global no se toca.

### D-016 · Spike del cerebro en la fase 0
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: la elección entre Agent SDK y CLI define la arquitectura del cerebro.
- Decisión: el spike (SDK frente a CLI, conectores, cuota y voz en Windows) va en la fase 0, antes de escribir código real.

### D-019 · Skills de runtime aislados
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: reemplazada por D-030
- Contexto: si Jarvis compartiera el `.claude/` de la raíz, cargaría los agentes y skills del equipo de desarrollo.
- Decisión: los skills de Jarvis en ejecución (`correo`, `todos`, `calendario`, `noticias`, `resumen-diario`) viven en `backend/runtime/.claude/skills/`. El cerebro se ejecuta con ese directorio como `cwd`.

### D-025 · Ubicación de los modelos de voz
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: Whisper (~0.5 GB) y Kokoro (~0.35 GB) se descargan una vez.
- Decisión: viven en `models/` dentro del repo, ignorada por Git.

### D-027 · Perfiles staging y production
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: probar features reales contra los datos del usuario es riesgoso, y los conectores están ligados a la cuenta personal.
- Decisión: existen los perfiles `staging` y `production`, que se eligen con la variable `JARVIS_ENV`. Staging es un **sandbox dentro de las mismas cuentas**:
  - Notion: la página "Jarvis Sandbox" con bases de prueba.
  - Calendar: el calendario secundario "Jarvis Test".
  - Gmail: la etiqueta `jarvis-test`, que un filtro aplica a los correos con `[JARVIS-TEST]` en el asunto enviados desde otra cuenta.

  Cada perfil tiene sus propios archivos de configuración. El perfil se aplica **en código**: en staging, el filtro de herramientas rechaza cualquier escritura cuyo destino no sea un recurso del sandbox.

### D-028 · Autonomía progresiva
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: el cerebro debe ganarse la libertad de escribir sobre los datos reales.
- Decisión: el cerebro empieza actuando solo sobre staging. En `production`, las escrituras de cada capacidad (TO-DOs y Notion, calendario, correo, resumen diario) están **bloqueadas en código** hasta que el usuario libera esa capacidad, después de que pasó sus pruebas en staging. Las liberaciones viven en el archivo de configuración `liberaciones`, que solo cambia con aprobación del usuario, y cada una se registra aquí. Las prohibiciones globales (D-001) no se liberan nunca.

## Proceso y equipo de agentes

### D-005 · Flujo de Git
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: `feature/<nombre>` → `development` → `master`.

### D-006 · Alcance del Reviewer
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: la cuota del plan Pro es limitada.
- Decisión: el Reviewer corre al cerrar cada fase y prueba **solo el alcance de esa fase**. La regresión completa la cubre el CI.

### D-007 · CI en GitHub Actions
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: `.github/workflows/ci.yaml` corre solo en los PR a `development` y a `master`. Las etapas son secuenciales y cada una se ejecuta solo si la anterior pasa:
  1. tests unitarios completos, linters y builds;
  2. gitleaks;
  3. Trivy, SBOM CycloneDX y security gate.

  La branch protection exige PR con los tres checks en verde, así que los push directos quedan bloqueados, también para el administrador. En local solo corre gitleaks (`tools/ci/gitleaks.ps1`), que el Orchestrator ejecuta antes de abrir cada PR. No hay hooks de Git.

### D-008 · Security gate
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: el gate bloquea **cualquier** vulnerabilidad CRITICAL o HIGH (tenga o no fix) y cualquier hallazgo de gitleaks. Las excepciones van en `.trivyignore` con motivo, fecha y revisión, y se registran aquí.

### D-009 · Lectura de cuota
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: un script de statusline del proyecto muestra el uso y lo escribe en `.claude/state/quota.json`. El Orchestrator lee ese archivo al empezar cada paso del plan.

### D-010 · Umbrales de cuota
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: sobre la ventana de 5 h:

  | Uso | Qué hace el Orchestrator |
  | --- | --- |
  | Menos de 70 % | Opera con normalidad. |
  | De 70 % a 90 % | No lanza el Reviewer ni el Context manager en modo limpieza. El smoke lo hace el usuario a mano con el markdown de `qa-analysis`. Solo toma tareas pequeñas. |
  | Más de 90 % | Termina la tarea en curso, escribe `HANDOFF.md` y propone pausar hasta el reinicio. |

  Si la cuota semanal pasa de 80 %, el Orchestrator avisa y prioriza.

### D-011 · Agente y skill por rol
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: cada rol tiene dos archivos:
  - `.claude/agents/<rol>.md` fija el modelo, las herramientas y las capacidades permanentes.
  - `.claude/skills/<rol>/SKILL.md` dice cuándo instanciar el rol y trae la plantilla de su prompt.

  El Orchestrator es la sesión principal, con Opus.

### D-012 · Estrategia de pruebas
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: las pruebas unitarias, de integración y e2e (Playwright) corren contra un **FakeBrain** con respuestas grabadas. Las pruebas con conectores reales son smoke, que corre el Reviewer o hace el usuario a mano:
  - con el perfil `staging` se prueban lecturas y escrituras sobre el sandbox;
  - con el perfil `production`, solo lecturas, hasta que la capacidad sea liberada (D-028).

### D-013 · TDD del Coder
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: el Coder trabaja con TDD y solo entrega con todo en verde:
  - backend: `pytest`, `ruff check`, `ruff format --check` y `pyright`;
  - frontend: `vitest`, `eslint` y `tsc --noEmit`.

  Los scripts PowerShell de herramientas se validan ejecutándolos.

### D-014 · Idioma
2026-12-13 · Decidió: usuario · Estado: vigente, salvo el idioma del producto (reemplazado por D-051)
- Decisión: en español van la documentación, los planes, `DECISIONS.md`, `GLOSSARY.md`, la UI y la voz. En inglés van el código, los identificadores, los comentarios y los commits.

### D-015 · Fases en rebanadas verticales
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: cada fase deja algo usable y probado en la UI. Orden: núcleo del backend → dashboard y TO-DOs → calendario y noticias → correo → resumen diario → voz y esfera → pulido.

### D-017 · Rutas de documentos
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión:
  - planes en `docs/Plans/`;
  - reportes del Reviewer en `tools/qa-analysis/reports/<fase>-<fecha>.md`;
  - `CLAUDE.md`, `GLOSSARY.md`, `DECISIONS.md`, `IMPLEMENTATION_LEDGER.md` y `HANDOFF.md` en la raíz.

### D-018 · CLAUDE.md como reglas para agentes
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: las reglas generales para agentes viven en `CLAUDE.md`, en la raíz, que Claude Code carga solo. No existe `AGENTS.md`.

### D-020 · README por carpeta
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Decisión: toda carpeta con código tiene un `README.md` breve con su propósito, sus archivos clave y cómo probarla. Quien cambia una carpeta actualiza su README.

### D-022 · Ledger de implementación
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: `IMPLEMENTATION_LEDGER.md` es el único registro del avance real por feature de la fase en curso. Usa cuatro estados: `pendiente`, `en curso`, `en revisión` y `terminada`. Se reescribe al iniciar cada fase y se limpia al cerrarla. Solo lo escribe el Orchestrator.

### D-023 · Handoff
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: `HANDOFF.md` guarda el contexto para retomar el trabajo si se agota la cuota de 5 h o la semanal. Es un solo archivo, que se sobrescribe cada vez.
  - **Cuándo se escribe:** al pasar el 90 % de la cuota, al pausar o al terminar una sesión con trabajo pendiente.
  - **Cuándo se lee:** al iniciar cada sesión.
  - **Cuándo se limpia:** cuando el trabajo se retoma y el ledger ya refleja el estado.

### D-024 · Autoridad de Git del Orchestrator
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: el Orchestrator hace commits, push de ramas `feature/*`, abre PRs y mergea a `development` cuando el CI está en verde. El PR de `development` a `master` siempre espera el OK explícito del usuario.

### D-026 · Ramas permanentes
2026-12-13 · Decidió: usuario · Estado: vigente
- Decisión: solo existen dos ramas permanentes:
  - `development`: staging del código (integración y pruebas reales);
  - `master`: la versión estable que el usuario usa a diario.

  No hay rama `staging`. Las ramas `feature/*` se borran al mergearse.

---

## Resultados de spikes

### D-029 · El cerebro usa el Agent SDK de Python
2026-12-13 · Decidió: resultado de spike (spike del cerebro) · Estado: vigente
- Contexto: había que confirmar que el Agent SDK usa la suscripción y ve los conectores de claude.ai (D-016).
- Decisión: el cerebro usa **`claude-agent-sdk`** (Python, probado con 0.2.193) y `CLAUDE_CONFIG_DIR=%USERPROFILE%\.claude-personal`.
  - Usa la suscripción: el `init` reporta `apiKeySource: none`.
  - Llamó de verdad a Google Calendar, Gmail y Notion.

  El fallback por CLI (`claude -p --output-format stream-json`) no se probó porque no hace falta; queda como contingencia documentada. El paquete pesa ~144 MB porque incluye el CLI.

### D-030 · Aislamiento del runtime: sin fuentes de configuración y skills como plugin local
2026-12-13 · Decidió: resultado de spike (aprobado por el usuario) · Estado: vigente · Reemplaza a D-019
- Contexto: con `cwd` dentro del repo y `setting_sources=["project"]`, Claude Code sube por los directorios y carga los agentes y skills de desarrollo. Con la fuente `user` carga los plugins personales (superpowers y otros). Un `cwd` fuera del repo carga la configuración de un proyecto no confiable.
- Decisión: el cerebro corre con **`setting_sources=[]`** y los skills de runtime van **empaquetados como plugin local** en `backend/runtime/plugin/` (`.claude-plugin/plugin.json` + `skills/<nombre>/SKILL.md`), cargados con `plugins=[{"type": "local", "path": ...}]`.
  - Resultado verificado: no carga agentes ni skills de desarrollo ni plugins personales. Los conectores de claude.ai siguen funcionando. Los skills de runtime quedan con prefijo (`<plugin>:<skill>`).
  - Siguen visibles los skills y agentes integrados de Claude Code. En la fase 1 se limitan las herramientas con la opción `tools` (debe incluir `ToolSearch`; ver D-033).
  - **Alcance del aislamiento:** aísla la *configuración* (lo que se carga como skills, agentes y plugins), no el *sistema de archivos*. Si el cerebro tiene herramientas de archivos, puede leer las carpetas de desarrollo del repo. Se acepta así: no es un riesgo hoy, y la no-meta "Presets de proyectos con Claude Code" (diseño §3) podría convertirlo en una funcionalidad (copiar o usar los skills de desarrollo como base de blueprints). Si hiciera falta cerrarlo, se restringen rutas en el hook `PreToolUse` (D-031).

### D-031 · Filtro de herramientas con un hook PreToolUse
2026-12-13 · Decidió: resultado de spike · Estado: vigente
- Contexto: había que bloquear herramientas en código, no solo en el prompt. Se probó con una herramienta de lectura inofensiva (Calendar `list_events`).
- Decisión: resultado de cada mecanismo:

  | Mecanismo | Resultado |
  | --- | --- |
  | Callback `can_use_tool` que niega | Bloquea |
  | `disallowed_tools` | Bloquea |
  | **Hook `PreToolUse`** que niega | Bloquea **aunque la herramienta esté en `allowed_tools`** |
  | `can_use_tool` con la herramienta en `allowed_tools` | **No se consulta** y la herramienta se ejecuta (el SDK lo advierte con `CanUseToolShadowedWarning`) |

  Por eso:
  - **El filtro de herramientas de Jarvis es un hook `PreToolUse`** que evalúa cada llamada (prohibiciones globales, perfil de datos D-027, liberaciones D-028, perfil de contexto).
  - **Segunda capa:** las prohibiciones globales van además en `disallowed_tools`.
  - **No se usa `allowed_tools` como compuerta.**

### D-032 · Cuota leída del RateLimitEvent del SDK
2026-12-13 · Decidió: resultado de spike · Estado: vigente
- Decisión: cada consulta del SDK emite un `RateLimitEvent` con `rate_limit_info.raw.unifiedWindows`:

  | Ventana | Campos |
  | --- | --- |
  | `five_hour` | `utilization` (0–1), `resetsAt` (epoch en segundos), `status` |
  | `seven_day` | `utilization` (0–1), `resetsAt` (epoch en segundos), `status` |

  La barra de cuota del dashboard se actualiza con ese evento tras cada llamada al cerebro.

### D-033 · Las herramientas de los conectores son diferidas
2026-12-13 · Decidió: resultado de spike · Estado: vigente
- Contexto: los conectores aparecen en el `init` de forma intermitente (en estado `pending`) o no aparecen, pero funcionan igual.
- Decisión: las herramientas de los conectores se cargan bajo demanda con **`ToolSearch`**. Consecuencias:
  - el runtime debe permitir `ToolSearch`;
  - la lista de herramientas del `init` no sirve para saber qué conectores hay;
  - los nombres de las herramientas son los mismos que en Claude Code (por ejemplo `mcp__claude_ai_Google_Calendar__list_events`).

### D-034 · Payload de cuota de la statusline confirmado
2026-12-13 · Decidió: resultado de spike · Estado: vigente
- Contexto: el plan de la fase 0 (§5) pedía confirmar en una sesión real el formato que Claude Code le pasa a la statusline.
- Decisión: el payload trae `rate_limits.five_hour` y `rate_limits.seven_day`, y `parseQuota` lo lee sin ajustes. En la primera lectura real dio 22 % de la ventana de 5 h y 5 % semanal, con `resetsAt` en epoch segundos y `level: normal`. `parseQuota` acepta tanto `used_percentage` (0–100) como `utilization` (0–1, igual que el SDK en D-032), así que el dashboard y la statusline pueden compartir esa normalización.

### D-035 · La voz local funciona en Windows sin PyTorch
2026-12-13 · Decidió: resultado de spike · Estado: vigente; la voz y el idioma cambian por D-051 (`am_liam`, inglés)
- Contexto: el plan de la fase 0 (§8) pedía confirmar que Whisper y Kokoro corren en esta PC con Python 3.12, sin PyTorch, con latencia y disco razonables.
- Decisión: se mantiene el stack del diseño: **faster-whisper `small` (int8, CPU)** para oír y **kokoro-onnx con `ef_dora`** para hablar. Medido con la frase de prueba (3.9 s de audio):

  | Métrica | Resultado | Criterio |
  | --- | --- | --- |
  | Síntesis | 1.5–1.9 s (0.48× tiempo real) | más rápida que tiempo real ✓ |
  | Transcripción | 2.3–2.9 s; texto idéntico | < 3 s para 5 s de audio ✓ (justo) |
  | Carga de modelos | Kokoro ~1.8 s, Whisper ~1.6 s | se cargan una vez al arrancar |
  | Disco | modelos 0.84 GB + entorno 0.31 GB | ≤ ~3 GB ✓ |
  | PyTorch | no se instala | ✓ |

  - **Fijar `av<19`** mientras `faster-whisper` siga en 1.2.1: PyAV 19 quitó el argumento `metadata_errors` que faster-whisper usa. Las versiones 14.3 y 14.4 de PyAV no tienen wheel para Windows y Python 3.12.
  - Whisper procesa ventanas fijas de 30 s, así que la latencia de órdenes cortas es casi constante (~2.3 s con `beam_size=1`, ~2.5 s con 5). En la fase 6 se usa `beam_size=1`. Si hiciera falta más velocidad, el siguiente paso es el modelo `base`.
  - Los modelos viven en `models/whisper-small/` y `models/kokoro/` (D-025). Las fuentes y versiones están en `tools/spikes/README.md`.

### D-036 · La protección de ramas la aplica el usuario
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: el plan de la fase 0 (§9.3) preveía que el Orchestrator ejecutara `tools/ci/protect-branches.ps1` una vez mergeado el CI.
- Decisión: el usuario define a mano la regla de protección de `development` y `master` en GitHub. El script queda como referencia de la configuración esperada (y su `-WhatIf` la imprime); el Orchestrator no lo ejecuta. Cuando el usuario avisa que la regla está activa, el Orchestrator abre el PR de prueba del gate (§9.4).
  - **Un solo check requerido: `security-gate`.** Es el último job del CI: depende de `tests-and-lint`, `gitleaks` y `trivy-sbom`, corre siempre (`if: always()`) y pasa solo si los tres terminaron en `success`. Si alguno falla, se salta o se cancela, falla. Así la regla no cambia cuando se agregan o renombran jobs.

### Lista candidata de prohibiciones globales (entrada para la fase 1)

Se armó con los nombres reales de las herramientas de los conectores de la cuenta personal. La decisión final se toma en el plan de la fase 1.

| Herramienta | Propuesta | Motivo |
| --- | --- | --- |
| Gmail `send_message`, `reply`, `forward` | **Prohibir siempre** | Anti-meta: enviar, responder o reenviar |
| Gmail `create_draft`, `update_draft`, `delete_draft` | **Prohibir siempre** | Un borrador es un paso previo al envío; Jarvis no los necesita |
| Gmail `mark_*_spam`, `delete_label`, `update_label` | Prohibir en v1 | No están entre los permisos de correo del diseño (leer, etiquetar, marcar leído/no leído, papelera y restaurar) |
| Gmail `download_gmail_attachment` | Prohibir en v1 | Sin uso previsto; reduce la superficie de inyección |
| Calendar `respond_to_event` | Prohibir en v1 | Envía una respuesta a otras personas (comunicación saliente) |
| Calendar `delete_event` | Permitir solo para deshacer un evento creado por Jarvis | El diseño pide deshacer al crear eventos |
| Notion `notion-delete-pages`, `notion-delete-databases` | Permitir solo con acción propuesta (confirmación) | Diseño §9.5: va a la papelera de Notion |
| Notion de comentarios, calendario de Notion, skills y memoria de Notion | Prohibir en v1 | Fuera del alcance del diseño |
| Google Docs, Sheets, Drive y Claude Docs | Prohibir | No son fuentes de Jarvis |

## Fase 1 — Núcleo del backend

### D-037 · Prohibiciones globales aprobadas
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: el spike dejó una lista candidata con los nombres reales de las herramientas (sección anterior); faltaba cerrarla para el filtro de la fase 1.
- Decisión: se aprueba **tal cual**. "Prohibir siempre" y "Prohibir" no se liberan nunca (D-028). "Prohibir en v1" solo se abre con una decisión nueva. Los permisos condicionales (borrar un evento creado por Jarvis para deshacer; borrar páginas o bases de Notion con confirmación, a la papelera) se aplican en el filtro.

### D-038 · Sonnet como modelo principal del cerebro
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: con el plan Pro, el modelo del cerebro compite por la cuota con las sesiones de desarrollo.
- Decisión: el cerebro usa **Sonnet** para conversación, órdenes y resumen diario, y Haiku para clasificación y tareas mecánicas (D-001). El modelo es configurable por orden.

### D-039 · Conversación con sesión y reinicio
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: la voz necesita entender referencias a lo dicho antes ("y el de mañana?").
- Decisión: Jarvis mantiene una **sesión** que recuerda el hilo mientras se usa el dashboard. Se reinicia tras **30 minutos sin órdenes** (configurable) o a pedido del usuario.

### D-040 · Configuración en YAML
2026-12-13 · Decidió: usuario · Estado: vigente
- Contexto: `fuentes-notion`, `reglas-correo`, `intereses-noticias` y `liberaciones` los edita el usuario, o Jarvis con su aprobación mostrando el cambio.
- Decisión: todos son **YAML** con esquema validado, uno por perfil (`config/<perfil>/<nombre>.yaml`). `reglas-correo.md` del diseño pasa a `reglas-correo.yaml`.
### D-041 · Filtro de lista blanca
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Decisión: toda herramienta que el cerebro usa debe estar en el catálogo del backend, con su capacidad, su tipo (lectura, escritura o borrado) y cómo extraer su destino. Lo que no está catalogado se rechaza.

### D-042 · Sin herramientas de archivos ni de shell en el runtime
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Decisión: las únicas herramientas integradas del runtime son `ToolSearch`, `Skill`, `WebSearch` y `WebFetch` (estas dos, solo en el contexto de noticias). Cierra para la v1 el matiz de D-030 (el runtime podía leer el repo). Se reabre con una decisión nueva si llega el caso de uso de blueprints.

### D-043 · Staging por procedencia
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Decisión: en staging, una escritura pasa solo si todos sus destinos son del sandbox: IDs fijos de `sandbox.yaml` o IDs que el cerebro leyó dentro del sandbox (los registra un hook `PostToolUse`). Si el destino no se puede determinar, se rechaza.

### D-044 · Almacén SQLite
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Decisión: caché, cola, progreso, acciones y procedencia viven en `data/jarvis.db` (`sqlite3` de la biblioteca estándar, modo WAL), con migraciones versionadas en código.

### D-045 · Configuración y datos fuera de Git
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Decisión: `config/staging/`, `config/production/` y `data/` se ignoran porque el repo es público. Se commitean los esquemas y `config/examples/`.

### D-046 · API solo local y con token
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Decisión: el servidor escucha en `127.0.0.1:8765`, valida `Host` y `Origin` (el propio servidor y Vite en `:5173`) y exige un token aleatorio por arranque (`X-Jarvis-Token` en HTTP y `?token=` en el WebSocket).
- Implementación (2026-12-16, feature "API, WebSocket de eventos y cuota"): apagar el access log de uvicorn no basta, porque uvicorn escribe la URL del WebSocket (con `?token=`) por su logger `uvicorn.error`. Por eso el servidor arranca con `log_config=None` y un handler propio con `RedactTokenFilter` que muestra `token=***`. Todo cambio en el logging debe conservar esta redacción. Además, `/docs`, `/redoc` y `/openapi.json` quedan apagados, y los 422 responden un mensaje fijo, sin repetir el cuerpo de la petición.

### D-047 · Las reglas del runtime van en el system prompt
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Decisión: con `setting_sources=[]` (D-030) no se carga ningún `CLAUDE.md`. Las reglas y la personalidad de Jarvis viven en `backend/runtime/SYSTEM.md`, que el backend agrega al system prompt de cada sesión. Reemplaza el `backend/runtime/.claude/CLAUDE.md` del plan general.

### D-048 · Una orden a la vez
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Decisión: las órdenes se encolan (FIFO) y el cerebro procesa una por vez; el cliente ve su posición en la cola.

### D-049 · Deshacer y aceptar con llamada exacta
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Decisión: cada acción ejecutada guarda su llamada inversa y cada propuesta, su llamada. Deshacer o aceptar corre el cerebro en contexto `exact`, donde el filtro solo permite esa herramienta con esos argumentos idénticos. La llamada exacta **no se salta** las reglas de "rechazo siempre" ni el perfil de datos: en staging debe apuntar al sandbox y en production la capacidad debe estar liberada (corrección hecha al implementar el filtro).

### D-050 · Los logs nunca guardan contenido
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Decisión: se registran nombre de herramienta, decisión, motivo, capacidad e IDs de destino. Nunca el `tool_input` completo, las respuestas de los conectores ni el texto de correos o páginas.

### D-051 · Jarvis trabaja en inglés con la voz `am_liam`
2026-12-13 · Decidió: usuario · Estado: vigente · Reemplaza en parte a D-014 (idioma del producto) y a D-035 (voz `ef_dora`)
- Contexto: las voces en español de Kokoro no convencieron al usuario, y encontrar voces personalizadas es complicado por ahora.
- Decisión: el **producto** Jarvis trabaja en inglés: voz, respuestas habladas y escritas, textos de la UI y `backend/runtime/` (system prompt y skills). Voz por defecto de Kokoro: **`am_liam`** (`lang="en-us"`), configurable. El reconocimiento de voz usa Whisper `small` con `language="en"` (sin descarga nueva; en la fase 6 se evalúa `small.en`). La documentación del proyecto sigue en español (D-014).
  - La personalidad de Jarvis se define en `backend/runtime/SYSTEM.md` (D-047); el Orchestrator la redacta en la fase 1 y el usuario la aprueba.
### D-052 · Eventos con invitados solo con confirmación
2026-12-13 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Contexto: crear o editar un evento con invitados les envía invitaciones por correo (comunicación saliente), igual que responder una invitación, que D-037 prohíbe.
- Decisión: un evento con `attendees`/`attendeeEmails` (al crear) o `addedAttendees`/`addedAttendeeEmails` (al editar) solo se ejecuta como **acción propuesta que el usuario acepta** (contexto `exact`, D-049). Los eventos sin invitados se crean directo y con deshacer. Las reuniones con Google Meet del diseño (§9.6) siguen siendo posibles con esa autorización.
### D-053 · Estructura de Notion de Jarvis
2026-12-16 · Decidió: Claude (aprobado por el usuario) · Estado: vigente · Reemplaza la parte de D-002 que hablaba de "cada base"
- Contexto: Una página de TO-DOs por proyecto más un dashboard general con métricas globales en vivo, como pidió el usuario; las métricas nativas de Notion solo funcionan sobre una base. Además, Refresh lee una sola base.
- Decisión: Una página raíz (`Jarvis` en production, `Jarvis Sandbox` en staging) con: arriba, los **9 gráficos de métricas** de `docs/Plans/PHASE_2_dashboard-todos.md` § 1.3, cada uno en un bloque plegable (nativos y en vivo; requieren Plus o Education Plus), la base **Projects** (`Name`, `Status` Planned/Active/Finished, `End (estimated)`) y **una sola base global `All TO-DOs`** (`Name`, `Status` Pending/In progress/Finished, `Project` → Projects, las 4 fechas de D-002 y las fórmulas `Overdue`, `Due this week`, `Cycle days`, `Delay days`). Cada proyecto es una fila de Projects y su página muestra un tablero de sus TO-DOs (vista filtrada). En production, las dos bases viven en una subpágina `Data` y la raíz muestra primero los gráficos y debajo las vistas enlazadas de Projects y de TO-DOs.

### D-054 · `fuentes-notion` v2
2026-12-16 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Contexto: Desaparece la necesidad de que el backend escriba configuración.
- Decisión: Registra `root_page_id`, `projects: {database_id, data_source_id}` y `todos: {database_id, data_source_id, project_property, status_map, dates}`. Como hay una sola base de TO-DOs, **crear o eliminar proyectos no cambia el archivo**: se escribe una vez al montar la estructura (con aprobación, D-040) y después solo a mano.

### D-055 · Lecturas y escrituras deterministas ("exact batch")
2026-12-16 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Contexto: El panel tiene que mostrar datos fieles y baratos; el modelo solo transporta.
- Decisión: Refresh y sincronizar no dependen del texto del modelo: el backend dicta las llamadas exactas (una lista), el cerebro las ejecuta en contexto `exact` con **Haiku** y el backend lee los datos del `tool_response` capturado en `PostToolUse`. En `exact`, cada llamada autorizada se permite **una sola vez**; cualquier otra se rechaza. Extiende D-049 de una llamada a una lista.

### D-056 · Herramientas locales de Jarvis
2026-12-16 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Contexto: El diseño exige que la voz y el clic recorran la misma ruta (cola local). Así una orden no escribe en Notion directamente y responder "qué tengo hoy" no gasta Notion.
- Decisión: (servidor MCP en proceso del SDK, prefijo `mcp__jarvis__`): `todos_list` (lee la caché, sin gastar Notion), `todo_set_status` (encola el cambio, la misma ruta que el clic), `todos_refresh` (pide una lectura de Notion), `project_create` y `project_finish`. Se catalogan como cualquier herramienta (D-041) con capacidad `todos_notion`.

### D-057 · Cuándo se lee Notion
2026-12-16 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Contexto: Respuesta del usuario: leer solo cuando hace falta, para cuidar la cuota.
- Decisión: Solo con: el botón Refresh, `todos_refresh` (la pide el modelo cuando la orden necesita datos frescos), y automáticamente después de una orden que **escribió** en una base registrada en `fuentes-notion`. Nunca al abrir el dashboard. La sincronización de la cola corre al pedirla, al cerrar la app y al arrancar si quedó algo pendiente (diseño § 9.4).

### D-058 · Token para el dashboard
2026-12-16 · Decidió: Claude (aprobado por el usuario) · Estado: vigente
- Contexto: Es la forma más simple de dar el token solo a la propia página.
- Decisión: FastAPI sirve `frontend/dist` y entrega `index.html` con el token del arranque en `<meta name="jarvis-token">`. En desarrollo, un plugin de Vite lee `data/session.token` y lo inyecta igual. Otro sitio web no puede leer ese HTML (misma política de origen y la validación de Origin de D-046).

### D-059 · En exacto, se ejecuta el input autorizado, no el del modelo
2026-12-17 · Decidió: Claude (aprobado por el usuario el 2026-12-19) · Estado: vigente
- Contexto: En el smoke real de la feature 4, Haiku a veces envuelve los argumentos de una llamada exacta como texto dentro de una clave `input`. El filtro la rechaza (`context`) y Haiku abandona el lote: el Refresh falla de forma intermitente (2 de 5 corridas).
- Decisión: En contexto `exact`, el `PreToolUse` reemplaza el input de la llamada por el de una llamada autorizada con cupo y el mismo nombre de herramienta (`updatedInput` del hook): si el input coincide exactamente con una, esa; si no, la primera de ese nombre que siga con cupo. El modelo solo elige la herramienta; lo que se ejecuta y lo que pasa por las capas 4 y 5 del filtro es siempre el input autorizado. Las llamadas que quedan `not_executed` se reintentan una vez en un lote nuevo. La instrucción exacta deja de usar la palabra "input". Refuerza D-055: nada fuera de la lista puede ejecutarse.
### D-060 · El Refresh lee vistas guardadas (modo `view`), no el modo `rows`
2026-12-17 · Decidió: Claude (aprobado por el usuario el 2026-12-19) · Estado: vigente
- Contexto: En el smoke real de la feature 4 se agotó el cupo compartido del workspace para consultas `sql` **y** `rows` ("Query Data Source allowance", plan Education Plus) tras unas 20 consultas en media hora; se reinicia en minutos. El plan (§ 1.4) suponía que `rows` no tenía límite. El modo `view` no tiene cupo propio de la herramienta y devuelve filas con la misma forma (`url`, propiedades por nombre, `Project` como texto JSON, `has_more`/`next_cursor`).
- Decisión: Refresh consulta, en modo `view` (`{"data": {"mode": "view", "view_url": "<url de la base>?v=<id de la vista>", "page_size": 100, "start_cursor"?}}`), una vista guardada "Jarvis · Open" de cada base (TO-DOs y Projects) con el filtro `Status != Finished`. Las URL van en `fuentes-notion` (`todos.open_view_url`, `projects.open_view_url`; amplía D-054). El backend vuelve a descartar los terminados por su cuenta (si alguien cambia el filtro de la vista en Notion, el panel sigue bien). La procedencia de las filas de una consulta `view` cuenta solo si la base de la `view_url` ya está observada dentro del sandbox. Las vistas las crea el Orchestrator al montar la estructura (staging: 2026-12-17; production: en el cierre). Jarvis no usa el modo `rows` ni `sql`.
### D-061 · En exacto se puede cargar una herramienta del lote con ToolSearch
2026-12-18 · Decidió: Claude (aprobado por el usuario el 2026-12-19) · Estado: vigente
- Contexto: Las herramientas de los conectores se cargan bajo demanda. En el smoke de la feature 5, `notion-update-page` no estaba cargada en el cliente efímero del lote exacto; Haiku solo puede cargarla con `ToolSearch`, que el filtro rechaza en exacto y la instrucción prohibía. Resultado: ninguna escritura exacta se ejecutaba (finalizar proyecto, sincronizar, aceptar propuestas).
- Decisión: En contexto `exact`, el filtro permite `ToolSearch` solo si su consulta es `select:<nombres>` y **todos** los nombres pertenecen a llamadas del lote autorizado; no gasta cupo y no cuenta como llamada del lote. Cualquier otra consulta de `ToolSearch` (por palabras clave o con nombres fuera del lote) se rechaza. La instrucción exacta indica cargar las herramientas que falten con `ToolSearch` y `select:`. No cambia D-055 ni D-059: lo único que se ejecuta contra los conectores sigue siendo lo autorizado.
### D-062 · Un TO-DO terminado sin sincronizar sigue visible en el panel
2026-12-19 · Decidió: Claude · Estado: vigente
- Contexto: Las vistas Hoy/Mañana (plan § 6) ocultan los `finished`. Con la cola local, un TO-DO marcado como terminado desaparecía del panel antes de subir a Notion: no se podía desmarcar con un clic y la prueba e2e del plan (§ 9: marcar → recargar → sigue marcado) no podía cumplirse.
- Decisión: Un TO-DO con un cambio en la cola que todavía no subió (`pending` o `syncing`) se muestra en la lista que le corresponde por su fin estimado (como si no estuviera terminado), con su estado en cola y la marca `pending_sync: true`. Desmarcarlo vuelve al estado original y cancela el cambio (la cola ya lo hace). Tras una sincronización correcta, el terminado deja de mostrarse; se deshace desde el panel de acciones. Los `finished` que llegan de Notion siguen sin mostrarse.

### D-063 · El dashboard abre el WebSocket con un ticket de un solo uso
2026-12-19 · Decidió: Claude · Estado: vigente
- Contexto: En el cierre de la fase 2, el Reviewer vio el token de la sesión en la consola de Chromium: cuando falla el WebSocket, el navegador imprime la URL `ws://…/ws?token=<token>`. El token también podría quedar en historiales o en logs de acceso. Amplía D-046 y D-058.
- Decisión: El dashboard pide un ticket con `POST /ws/ticket` (protegida por el token, como el resto de la API) y abre `/ws?ticket=<ticket>`. El ticket es aleatorio, vale una sola vez y caduca a los 30 segundos; un ticket usado, caducado o desconocido se rechaza como un token inválido. El backend sigue aceptando `?token=` para los clientes que no son navegador (`ws_client.py`, scripts). Los tickets viven solo en memoria y no se loguean.

### D-064 · En production, las escrituras de Notion se limitan a la página "Jarvis"
2026-12-19 · Decidió: usuario · Estado: vigente
- Contexto: Al liberar `todos_notion` en production tras la fase 2, el Orchestrator encontró que el filtro, con la capacidad liberada, permitía escribir en cualquier destino de esa capacidad (en staging sí se limita al sandbox, D-027 y D-043). El usuario había aprobado la liberación con la condición de que Jarvis solo escribiera dentro de "Jarvis". La liberación se revirtió el mismo día, antes de cualquier escritura.
- Decisión: En production, una escritura de una capacidad liberada se permite solo si **todos** sus destinos están dentro del árbol de `root_page_id` de `fuentes-notion` de production. Se aplica la misma procedencia que en staging (D-043): IDs observados cuyo `ancestor-path` contiene la raíz, filas leídas de una base ya observada y lo que Jarvis creó ahí. Un destino no observado o fuera del árbol se rechaza (`rule="profile"`). Sin `fuentes-notion` de production, toda escritura de Notion se rechaza. Con el límite implementado y probado, se libera `todos_notion` en production (decisión del usuario del 2026-12-19) tras un smoke real: marcar, sincronizar y deshacer un TO-DO.
- Liberación: `todos_notion` liberado en production el 2026-12-19 (`config/production/liberaciones.yaml`, `decision: "D-064"`) tras el smoke real: Refresh, marcar "in progress", sincronizar, comprobar en Notion y deshacer (estado y `Start (actual)` restaurados); una orden para renombrar una página fuera de "Jarvis" se rechazó con `rule=profile`.

### D-065 · Fechas lee los calendarios visibles, con exclusiones
2026-12-19 · Decidió: usuario · Estado: vigente
- Contexto: Plan de la fase 3. El diseño pide "todos los calendarios visibles", pero no había decisión sobre cuáles.
- Decisión: El panel de Fechas lee todos los calendarios que devuelve `list_calendars` (principal, compartidos y suscritos), menos los listados en `config/<perfil>/calendario.yaml` → `exclude` (por `id` o por nombre exacto). Las lecturas no tienen límite de destino; las escrituras siguen D-028, D-043 y D-070.

### D-066 · Temas y forma de las noticias
2026-12-19 · Decidió: usuario · Estado: vigente
- Contexto: Plan de la fase 3 (§ 1.1 de `docs/Plans/PHASE_3_calendario-noticias.md`).
- Decisión: Los temas son: Tecnología e IA; Finanzas y mercados; Liga Española (FC Barcelona, Real Madrid); Champions League (Barcelona, Real Madrid, Inter de Milán); Tenis (Grand Slams, Carlos Alcaraz, Jannik Sinner, Alexander Zverev); El Salvador; Cine y series (Marvel, DC, Star Wars); Videojuegos (Five Nights at Freddy's). Van en `config/<perfil>/intereses-noticias.yaml`, con 3 titulares por tema (`max_headlines`, ajustable entre 3 y 5), en el idioma de la fuente y sin traducir.

### D-067 · Ventana de Fechas
2026-12-19 · Decidió: Claude (aprobado por el usuario el 2026-12-19) · Estado: vigente
- Decisión: Fechas muestra desde el inicio de hoy hasta el final del sexto día siguiente (7 días contando hoy), en la zona horaria del calendario principal. Los eventos de hoy ya pasados se muestran atenuados y los de todo el día van arriba de su día. Cada evento muestra hora, título, calendario (si no es el principal) y el enlace de Meet si lo tiene.

### D-068 · Editar un evento exige conocer su estado previo, y deshacer lo restaura
2026-12-19 · Decidió: Claude (aprobado por el usuario el 2026-12-19) · Estado: vigente
- Decisión: `update_event` solo se permite si el backend tiene una foto previa del evento (caché de Fechas o respuesta de `get_event`, `create_event` o `update_event`). La inversa es un `update_event` exacto (D-049) que restaura solo los campos tocados. Campos editables: `summary`, `startTime`, `endTime`, `allDay`, `location`, `description`. Meet solo se agrega al crear (la inversa de crear es borrar el evento). Sin foto, el filtro rechaza con motivo claro y el skill lee antes con `get_event`.

### D-069 · Noticias usa solo WebSearch, en un lote exacto por tema, con datos estructurados
2026-12-19 · Decidió: Claude (aprobado por el usuario el 2026-12-19) · Estado: vigente
- Decisión: El Refresh de Noticias es un lote exacto (D-055) en contexto `noticias` (D-042), con un `WebSearch` por tema (`allowed_domains` desde `sites`). Titular, enlace y medio salen de los resultados estructurados de la búsqueda, nunca del texto del modelo. Sin `WebFetch`. Enlaces solo `http(s)`, en otra pestaña con `rel="noopener noreferrer"`; los títulos se muestran como texto. Si la captura real muestra que `WebSearch` no devuelve resultados estructurados, se vuelve a decidir antes de implementar el lector.

### D-070 · En production, las escrituras de calendario se limitan al calendario principal
2026-12-19 · Decidió: Claude (aprobado por el usuario el 2026-12-19) · Estado: vigente
- Decisión: Cuando se libere `calendar` en production, crear, editar y deshacer solo se permiten con `calendarId` ausente o `primary`. Los calendarios compartidos y suscritos se leen pero no se tocan. Mismo patrón que D-064. En staging rige D-043 (solo "Jarvis Test").

### D-071 · Cada panel tiene su Refresh y las escrituras de calendario lo actualizan al instante
2026-12-19 · Decidió: Claude (aprobado por el usuario el 2026-12-19) · Estado: vigente
- Decisión: Fechas y Noticias tienen su propio botón Refresh y no se leen al abrir el dashboard (D-057). Una escritura de calendario actualiza Fechas desde la respuesta de la escritura, sin volver a leer: crear agrega, editar reemplaza y el deshacer de crear quita.

### D-072 · El registro de eventos de Jarvis compara calendario y evento
2026-12-19 · Decidió: Claude (aprobado por el usuario el 2026-12-19) · Estado: vigente
- Contexto: Riesgo anotado en la fase 1: `is_jarvis_event` comparaba solo el `eventId`.
- Decisión: El registro de eventos creados por Jarvis guarda el par (`calendarId` resuelto, `eventId`) y `delete_event` solo se permite si coincide el par. `primary` y la ausencia de `calendarId` cuentan como el mismo calendario.

### D-073 · Zonas horarias reales con `tzdata`
2026-12-22 · Decidió: Claude · Estado: vigente
- Contexto: En Windows, Python no trae la base de zonas IANA y `ZoneInfo("America/El_Salvador")` falla. El encargo 2a de la fase 3 cayó a un desfase fijo UTC-6, que vale para El Salvador (sin horario de verano) pero no para eventos o calendarios en otras zonas.
- Decisión: El backend agrega la dependencia `tzdata` (paquete de datos de la PSF, sin código nativo) y usa `ZoneInfo` con la zona que informa el calendario principal. El respaldo, si una zona no existe, es `America/El_Salvador` y no un desfase fijo.

### D-074 · `calendar` liberado en production, solo en el calendario principal
2026-12-22 · Decidió: usuario · Estado: vigente
- Contexto: La fase 3 se cerró en `master` (#43) con el smoke del Reviewer en verde. En production, crear y editar eventos seguía bloqueado (D-028).
- Decisión: Se libera la capacidad `calendar` en `config/production/liberaciones.yaml`. Según D-070, las escrituras (crear, editar y deshacer) solo van al calendario principal; los compartidos y los suscritos, como los festivos, solo se leen. Los eventos con invitados siguen pasando por propuesta (D-052). La liberación queda sujeta a un smoke real en el principal: crear un evento de prueba, editarlo y deshacer las dos cosas. Si el smoke falla, se revierte.
- Resultado (2026-12-22): el primer smoke encontró dos bugs de claves del calendario principal (la edición sin foto y el reintento del deshacer bloqueado), corregidos en `feature/fix-calendar-primary`. El segundo smoke pasó completo en el principal: crear, editar (título y hora), deshacer la edición (valores exactos) y deshacer la creación. No quedó ningún evento de prueba. La liberación queda firme.

### D-075 · Ninguna oferta se conserva: todo lo promocional va a la papelera
2026-12-22 · Decidió: usuario · Estado: vigente
- Contexto: Entrevista inicial de ofertas de la fase 4 (diseño § 9.3). El usuario casi nunca abre las promociones.
- Decisión: `offers_of_interest` empieza vacío. Todo correo promocional que no coincida con otra regla se clasifica como basura y va a la papelera con deshacer (restaurar). El usuario puede agregar empresas o categorías después en `reglas-correo.yaml`.

### D-076 · La limpieza inicial del rezago cubre solo los no leídos
2026-12-22 · Decidió: usuario · Estado: vigente
- Contexto: El diseño estima unos 672 no leídos (§ 9.3). Procesar toda la bandeja gastaría bastante más cuota y tocaría correo que el usuario ya vio.
- Decisión: El simulacro y la ejecución de la limpieza inicial procesan solo los correos **no leídos** de la bandeja de entrada (incluidas las pestañas Promociones y Actualizaciones). Lo leído no se toca. La ejecución sigue exigiendo la aprobación del usuario sobre el simulacro y que `mail` esté liberado en production (D-028).

### D-077 · El lote de prueba del sandbox de correo llega desde otra cuenta del usuario
2026-12-22 · Decidió: usuario · Estado: vigente
- Contexto: El sandbox de staging de Gmail es la etiqueta `jarvis-test` (D-043) y la fase 4 necesita un lote variado: importante, informativo, basura, dudoso y uno con instrucciones maliciosas.
- Decisión: El Orchestrator redacta los textos de los correos de prueba y el filtro de Gmail que les pone `jarvis-test`. El usuario crea la etiqueta y el filtro y envía los correos desde otra cuenta suya, para que los remitentes sean distintos y se prueben las reglas por remitente. Jarvis nunca envía correos (prohibido en v1).

### D-078 · Remitentes importantes y etiquetas propias, configurables después
2026-12-22 · Decidió: usuario · Estado: vigente
- Contexto: Grilling de la fase 4. El usuario configurará luego qué remitentes son siempre importantes y quiere etiquetar en Gmail el correo de ciertas cuentas (por ejemplo "ESEN" para su trabajo o "Finanzas").
- Decisión:
  - `always_important` empieza vacío. El usuario agrega remitentes o dominios (por ejemplo, el de una institución) editando `reglas-correo.yaml` o con una orden a Jarvis, que la convierte en una propuesta de regla que el usuario acepta. Un correo que coincide se clasifica siempre como importante.
  - Hay reglas de **etiquetas propias** (`labels`): cada una asocia una etiqueta de Gmail del usuario a remitentes, dominios o asuntos. Jarvis aplica la etiqueta al correo que coincide, con deshacer. Se configuran igual (archivo u orden con propuesta).
  - Clasificar no agrega etiquetas por clase (no hay "Jarvis/Informativo" ni similares): informativo → leído, basura → papelera, importante y dudoso no se tocan. Las únicas etiquetas son las propias del usuario.

### D-079 · En production, el correo solo se escribe sobre mensajes que Jarvis observó
2026-12-22 · Decidió: Claude (aprobado por el usuario el 2026-12-22) · Estado: vigente
- Contexto: Con `mail` liberado, el filtro no comprobaba el destino de las escrituras de Gmail en production (`tools/filter.py`).
- Decisión: Una escritura de Gmail en production se permite solo si su `messageId` o `threadId` apareció en una lectura de triage o de limpieza de la misma pasada. Solo se admiten papelera y restaurar, marcar leído o no leído (`UNREAD`) y agregar o quitar una etiqueta propia que figure en las reglas `labels` del perfil. Las etiquetas de sistema siguen rechazadas. `create_label` queda fuera en la v1. Mismo patrón que D-064 y D-070.

### D-080 · Las reglas de correo se aplican en código y el modelo solo clasifica metadatos
2026-12-22 · Decidió: Claude (aprobado por el usuario el 2026-12-22) · Estado: vigente
- Decisión: `reglas-correo.yaml` se evalúa en Python primero. Lo que no resuelve lo clasifica Haiku en el contexto `mail` (sin herramientas de conector) viendo solo remitente, asunto, fragmento, fecha y categoría de Gmail, nunca el cuerpo completo. El modelo devuelve la clase con la herramienta local `mail_classes` (esquema cerrado). Las escrituras las arma el backend en un lote exacto (D-055); el modelo nunca decide una llamada de Gmail.

### D-081 · A la papelera solo con dos señales de basura
2026-12-22 · Decidió: Claude (aprobado por el usuario el 2026-12-22) · Estado: vigente
- Decisión: Un correo va a la papelera automáticamente solo si una regla `junk` lo marca, o si el modelo dice basura y Gmail lo tiene en Promociones o Spam. Sin la segunda señal, o si coincide con `always_important` o `labels`, no va a la papelera (queda dudoso o en su clase de regla). Todo envío a la papelera tiene deshacer y se reporta.

### D-082 · Los dudosos son preguntas en Acciones y resolverlas propone una regla
2026-12-22 · Decidió: Claude (aprobado por el usuario el 2026-12-22) · Estado: vigente
- Decisión: Tipo de acción nuevo `question` con tres respuestas (importante, informativo, basura). Responder ejecuta la acción con deshacer y crea una propuesta de regla que muestra el cambio exacto; aceptarla escribe `reglas-correo.yaml` de forma atómica con deshacer. El contenido de un correo nunca crea ni cambia una regla sin esa aceptación.

### D-083 · El triage normal procesa solo el correo nuevo desde la última pasada
2026-12-22 · Decidió: Claude (aprobado por el usuario el 2026-12-22) · Estado: vigente
- Decisión: Se guarda la marca de la última pasada. La búsqueda es `in:inbox is:unread` desde esa marca, con un máximo de 50 mensajes por pasada; si quedan más, se dice y sigue en el próximo Refresh. Sin pasada previa, el triage espera a la limpieza inicial o procesa los últimos 7 días si el usuario lo pide.

### D-084 · Las etiquetas propias se aplican en código y protegen de la papelera
2026-12-22 · Decidió: Claude (aprobado por el usuario el 2026-12-22) · Estado: vigente
- Decisión: Las reglas `labels` se evalúan en Python y son independientes de la clase. Un correo que coincide nunca va a la papelera automáticamente. Una etiqueta se agrega solo si el correo no la tenía, para que la inversa sea exacta. Las reglas `labels` y `always_important` se agregan por archivo o por una orden que crea una propuesta (herramienta local `mail_rule_propose`, no disponible en el contexto `mail`).

### D-085 · Deshacer la papelera de Gmail es restaurar y volver a poner INBOX
2026-12-22 · Decidió: Claude · Estado: vigente
- Contexto: Captura real (plan de la fase 4, § 1.3): `trash_message` quita `INBOX` y `untrash_message` no lo devuelve, así que el correo restaurado queda fuera de la bandeja.
- Decisión: La inversa de `trash_message` es compuesta: `untrash_message` y después `update_message_labels` con `addLabelIds:["INBOX"]`, solo si la foto previa del mensaje tenía `INBOX`. En production, D-079 admite poner `INBOX` únicamente como segundo paso de esa inversa. Como `trash`, `untrash`, `label` y `unlabel` responden `{}`, el resultado se confirma con una lectura posterior y no con la respuesta.

### D-086 · Deshacer de correo y órdenes del chat bajo D-079
2026-12-22 · Decidió: Claude · Estado: vigente
- Contexto: D-079 exige una pasada abierta para escribir en Gmail en production. Así quedaban fuera dos casos legítimos: deshacer días después una papelera de Jarvis, y una orden del chat ("trash the email from X") que lee y luego escribe.
- Decisión:
  - **Deshacer:** se admite fuera de una pasada solo como la inversa exacta de una acción ejecutada por Jarvis. La acción guarda el `messageId` y la foto de `labelIds` de su pasada, y el filtro deja pasar únicamente esas llamadas sobre ese mensaje (lote exacto, D-049 y D-055).
  - **Órdenes del chat:** cada orden que puede tocar correo abre su propia pasada mientras dura, y lo que lee en esa orden queda observado. Una escritura sobre un mensaje que la orden no leyó se rechaza.
  - **Staging:** la observación de `label:jarvis-test` guarda también los `labelIds` como foto, así que una papelera del chat en el sandbox es deshacible.
- Nota a D-081: el conector de Gmail no muestra el contenido de Spam (lo omite por seguridad, captura del 2026-12-22), así que la única segunda señal real es Promociones. El triage nunca lee ni toca Spam.

### D-087 · Las reglas aceptadas se insertan en el YAML sin reescribirlo, y responder una duda vuelve a leer el correo
2026-12-22 · Decidió: Claude · Estado: vigente
- Contexto: Feature 3 de la fase 4 (D-082). Reescribir `reglas-correo.yaml` con un volcado de YAML borraría los comentarios del usuario. Responder una duda escribe en Gmail, y en production eso exige una pasada (D-079).
- Decisión:
  - **Insertar una regla aceptada:** se agrega como líneas al final de su lista (`always_important`, `informational_only`, `junk` o `labels`). Si la lista está escrita como `[]`, esa línea pasa a la forma en bloque. El resultado se valida cargándolo con el esquema antes de reemplazar el archivo de forma atómica. Si la estructura no es la esperada, la aceptación falla con un mensaje claro y el archivo queda igual. El deshacer restaura los bytes anteriores exactos. Las reglas se recargan sin reiniciar.
  - **Datos de la pregunta:** guarda remitente, asunto y fragmento en la base local, solo para mostrarlos como texto plano. No se registran en los logs.
  - **Responder una duda:** abre una pasada, vuelve a leer el mensaje con `get_message` (lote exacto de lectura) y después escribe en otro lote exacto.
  - **Propuesta por remitente o por dominio:** es por dominio salvo en los dominios de correo genérico (gmail.com, outlook.com, hotmail.com, yahoo.com, icloud.com, proton.me y similares, en una lista fija), que van por dirección exacta.

### D-088 · La limpieza inicial se hace por categoría de Gmail
2026-12-22 · Decidió: usuario · Estado: vigente
- Contexto: El rezago real es de 3 857 no leídos en la bandeja (plan de la fase 4, § 1.3), casi 6 veces lo que estimaba el diseño. Complementa D-076.
- Decisión: Cada categoría de Gmail tiene su propio simulacro y su propia aprobación, en este orden: Promociones, Social, Actualizaciones y Principal. Cada tanda se puede reanudar y cabe en una sesión. La ejecución sigue exigiendo la aprobación del usuario sobre su simulacro y que `mail` esté liberado en production (D-028).

### D-089 · En la limpieza inicial, Promociones y Social se deciden por categoría sin el modelo
2026-12-22 · Decidió: usuario · Estado: vigente
- Contexto: Ahorrar cuota en el rezago (~45 lotes de clasificación). Es una excepción a D-080 y D-081 válida solo para la limpieza inicial.
- Decisión:
  - En la limpieza inicial, lo que está en `CATEGORY_PROMOTIONS` va a la papelera y lo que está en `CATEGORY_SOCIAL` se marca como leído, sin pasar por el modelo.
  - Las reglas del usuario ganan siempre: `always_important` y `labels` nunca van a la papelera. `informational_only` y `junk` aplican como en el triage.
  - Actualizaciones y Principal se clasifican con el modelo como en el triage (D-080 y D-081).
  - La segunda salvaguarda es el simulacro: el usuario ve la lista, puede excluir correos y aprueba.
  - El triage diario no cambia.

### D-090 · `mail` liberado en production
2026-12-22 · Decidió: usuario · Estado: vigente
- Contexto: Fase 4 cerrada (PR #53 a `master`; Reviewer: apto con observaciones). El usuario eligió liberar con un smoke pequeño.
- Decisión: `mail` pasa a `released: true` en `config/production/liberaciones.yaml`. Jarvis puede, en production y solo sobre correos que acaba de leer (D-079, D-086):
  - marcar leído o no leído;
  - mandar a la papelera con deshacer (D-085);
  - poner o quitar las etiquetas propias de `labels`.
  Nunca envía, responde ni reenvía (D-037). La limpieza del rezago se ejecuta categoría por categoría, con la aprobación del usuario de cada simulacro (D-088). Primero se hace un triage real del correo de las últimas 24 h, que se revisa con el usuario.

### D-091 · Acciones de correo con contexto y "Keep" para confirmar un cambio
2026-12-22 · Decidió: usuario (pedido), detalles: Claude · Estado: vigente
- Contexto: Tras el primer triage real, el usuario notó que "Moved a message to the trash" no dice de quién ni de qué era el correo, ni por qué Jarvis lo movió. También pidió una forma de dar por bueno un cambio para que deje de ocupar el panel de Acciones.
- Decisión:
  - **Contexto en las acciones de correo:** cada acción de correo (triage, respuesta a una duda y lote de limpieza) guarda localmente el nombre del remitente (o su dirección si no hay nombre), el asunto recortado y el motivo: la clase y su origen (regla, categoría de Gmail o modelo), por ejemplo "Promotions", "junk rule" o "informational". El panel los muestra como texto plano, por ejemplo: `Moved to trash · PedidosYa — ¿Regalo de último momento? · Promotions`. Nada de eso va a los logs.
  - **Keep:** toda acción ejecutada que se pueda deshacer, de cualquier capacidad, tiene un botón **Keep**. Pasa la acción al estado `kept`: deja de mostrarse en el panel de Acciones y ya no se puede deshacer, porque el cambio queda permanente. **Keep all** hace lo mismo con todas las ejecutadas visibles. No toca preguntas ni propuestas pendientes, que siguen pidiendo su respuesta. Keep no llama a ningún conector.

### D-092 · Frescura del resumen diario
2026-12-23 · Decidió: usuario · Estado: vigente
- Decisión: Cada resumen relee siempre el calendario, los TO-DOs de Notion y el correo nuevo (triage). Las noticias se releen solo si su última lectura tiene más de 3 h; si no, se reusa la caché.

### D-093 · Cómo nombra el resumen a los correos importantes
2026-12-23 · Decidió: usuario · Estado: vigente
- Decisión: Una frase por correo importante, "remitente: de qué trata", escrita con el asunto y el fragmento. Nunca se usa el cuerpo completo.

### D-094 · La limpieza del rezago va después de la fase 5
2026-12-23 · Decidió: usuario · Estado: reemplazada por D-099
- Decisión: La limpieza real de los no leídos (D-076, D-088, D-089) se hace al terminar la fase 5, por categoría y con la aprobación de cada simulacro.

### D-095 · El resumen se arma en código y el modelo solo redacta
2026-12-23 · Decidió: Claude (aprobado por el usuario el 2026-12-23) · Estado: vigente (el largo cambia en D-122)
- Decisión:
  - **Armado:** el backend junta las cinco secciones (fechas de hoy, correos importantes, TO-DOs de hoy, limpieza de correo, titulares) como JSON con topes por sección.
  - **Redacción:** la hace Sonnet en el contexto `summary`, sin ninguna herramienta, con los datos delimitados y escapados.
  - **Validación:** el texto trae las marcas `[[dates]]`, `[[mail]]`, `[[todos]]`, `[[cleanup]]` y `[[news]]`. El código comprueba que estén en orden y que el largo esté entre 300 y 450 palabras.
  - **Respaldo:** si la validación falla, el texto sale de una plantilla determinista y se anota `fallback: true`.
  - El contenido de los datos es dato, nunca instrucción.

### D-096 · El triage guarda los datos de los correos importantes e informativos
2026-12-23 · Decidió: Claude (aprobado por el usuario el 2026-12-23) · Estado: vigente
- Decisión:
  - **Qué se guarda:** remitente, asunto, fragmento y fecha de los correos `important` e `informational` de cada pasada, solo en la base local y nunca en los logs.
  - **"Importantes de hoy":** los de las pasadas de las últimas 24 h que siguen sin leer según la última lectura.

### D-097 · Un resumen a la vez, guardado y con su consumo medido
2026-12-23 · Decidió: Claude (aprobado por el usuario el 2026-12-23) · Estado: vigente
- Decisión:
  - **Guardado:** cada resumen queda en SQLite con su texto, sus secciones, `fallback`, la fecha y la cuota antes y después (5 h y 7 días).
  - **Uno a la vez:** `POST /summary` responde 409 si hay uno en curso.
  - **Medición:** la medición real del cierre de la fase 5 se registra en este archivo.

### D-098 · Consumo de cuota de un resumen diario (medición real)
2026-12-23 · Decidió: Claude (medición pedida por el plan general) · Estado: vigente
- Decisión: Queda registrado el consumo medido en production con el cerebro real (plan Pro, cuenta personal):
  - **Resumen completo** (relee calendario, Notion y correo nuevo, con las 8 búsquedas de noticias, el triage de un correo y la redacción en Sonnet): unos 2 puntos de la ventana de 5 h (13 % → 15 %) y 1 punto de la semanal (18 % → 19 %). El "antes" es la lectura de la statusline justo antes, sin otros agentes corriendo. Tardó 79 s, con 349 palabras y sin respaldo.
  - **Resumen con las noticias reusadas** (D-092): menos de 1 punto de la ventana de 5 h (15 % → 15 %). Tardó 45 s, con 339 palabras y sin respaldo.
  - **En staging:** 436 palabras en 95 s, sin respaldo.
- Consecuencia: un resumen al día cuesta poco frente a la ventana de 5 h. Por ahora no hace falta cambiar D-092.

### D-099 · La limpieza del rezago va después de la fase 7
2026-12-23 · Decidió: usuario · Estado: vigente · Reemplaza a D-094
- Decisión: La limpieza real de los no leídos (D-076, D-088, D-089) se hace al terminar la fase 7, antes de lo avanzado (fase 8), por categoría y con la aprobación de cada simulacro.

### D-100 · Jarvis habla siempre y lee el resumen diario
2026-12-23 · Decidió: usuario · Estado: vigente
- Decisión: Toda respuesta de Jarvis se dice en voz alta, también las de órdenes escritas. Un botón de silencio corta el audio y se recuerda. El resumen diario se lee en voz alta al terminar; se puede detener, y el subtítulo avanza con la voz.

### D-101 · Referencias visuales de la esfera
2026-12-23 · Decidió: usuario · Estado: vigente
- Decisión: La esfera toma ideas de cuatro referencias del usuario:
  - **`jarvis-ai-orb-web-animation`** (la principal): partículas sobre una esfera de Fibonacci, núcleo con efecto Fresnel, anillos, filamentos, brillo aditivo y estados con transición suave;
  - **"Particle Orb" de CodePen:** partículas en órbita;
  - **"Particle Sphere Repel" de Scrollhaus:** partículas que se apartan del cursor;
  - **"AI Voice Command Ripple" de CodeShack:** ondas que se expanden al escuchar; además, la esfera se expande con el volumen.
- La esfera es original: código propio, sin copiar código y sin la representación de J.A.R.V.I.S. de Marvel.

### D-102 · Colores de la esfera
2026-12-23 · Decidió: usuario · Estado: vigente
- Decisión: Por defecto, verde neón con aqua. Se configuran desde un selector en el dashboard con dos colores y presets; se guardan en la PC y se aplican al instante.

### D-103 · La esfera reacciona al cursor de forma sutil
2026-12-23 · Decidió: usuario · Estado: vigente
- Decisión: Las partículas se apartan un poco al pasar el cursor. El clic al centro sigue siendo el micrófono.

### D-104 · Ruta de la voz
2026-12-23 · Decidió: Claude (aprobado por el usuario el 2026-12-23) · Estado: vigente
- Decisión:
  - **Oír:**
    - el navegador graba en mono a 16 kHz, con un tope de 30 s, y manda el WAV a `POST /voice/transcribe`;
    - Whisper transcribe en un hilo aparte;
    - el texto entra por la misma ruta y los mismos filtros que una orden escrita.
  - **Hablar:**
    - la respuesta final se parte en frases y el navegador pide cada una a `POST /voice/speak` (Kokoro → WAV);
    - las reproduce en orden; un `AnalyserNode` mueve la esfera y el subtítulo sigue la frase que suena.
  - **Privacidad:** el audio nunca se guarda, y ni el audio ni el texto van a los logs.
  - **Modelos:** se cargan una vez en segundo plano. Sin modelos, Jarvis sigue en texto.
  - **Configuración y pruebas:** la configuración va en `voz.yaml`. Las pruebas usan motores falsos. `small.en` se adopta solo si transcribe igual o mejor y más rápido.

### D-105 · La esfera 3D
2026-12-23 · Decidió: Claude (aprobado por el usuario el 2026-12-23) · Estado: vigente
- Decisión:
  - **Tecnología:** `three` con `@react-three/fiber`.
  - **Elementos:** partículas sobre una esfera de Fibonacci (unas 2 500, o 1 000 en calidad baja), núcleo con efecto Fresnel, anillos punteados, partículas en órbita y filamentos, con brillo aditivo.
  - **Estados**, con transición suave:
    - reposo: giro lento;
    - escuchando: se expande con el volumen y nacen ondas desde el borde;
    - pensando: gira más rápido y pulsa;
    - hablando: vibra y brilla con la amplitud del audio.
  - **Cursor:** apartamiento sutil.
  - **Paleta:** sale de dos colores, guardada en `localStorage`.
  - **Respaldos:** con reduced-motion, la esfera queda casi quieta; sin WebGL, se usa la esfera 2D.
  - **Rendimiento:** pausa en segundo plano, tope de 60 fps y DPR ≤ 2.

### D-106 · Botones y paneles siguen la paleta de la esfera
2026-12-23 · Decidió: Claude (el usuario pidió mejorar botones y paneles al revisar la esfera) · Estado: vigente
- Decisión: Los botones, el foco y los detalles de los paneles toman su acento de la paleta de la esfera (D-102), por variables CSS. Si el color elegido es muy oscuro, el acento se aclara hasta ser legible. Los colores con significado (cuota, avisos y errores) no cambian con la paleta.

### D-107 · La voz en el dashboard
2026-12-23 · Decidió: Claude (detalle de D-100, D-103 y D-104) · Estado: vigente
- Decisión:
  - **Qué se dice:** solo el texto que llega en vivo por los eventos `text`, con el mismo contenido que se ve. Nunca lo recuperado al recargar, ni los errores ni los avisos.
  - **Cuándo se dice:** cada frase se pide en cuanto está completa, sin esperar el final de la respuesta. El resto se dice al llegar `done` o `error` de esa orden, o el estado `idle`. Los trabajos en cola, como el resumen diario, no publican `done`.
  - **Turnos:** dos respuestas seguidas suenan en orden. Una orden nueva del usuario (hablada, escrita o el botón del resumen), ⓧ, `Esc` o el silencio cortan lo que suena; lo cortado no se retoma. Un trabajo de fondo no corta la voz ni borra la respuesta de la pantalla.
  - **Frases:** sin marcas de Markdown ni caracteres de control, de 240 caracteres como máximo. Las más largas se parten en una coma o un espacio.
  - **Subtítulo:** mientras habla muestra la frase que suena. Al terminar, en silencio o sin voz, muestra la respuesta completa en un área de altura fija con scroll.
  - **Teclado mientras graba:** `Espacio` y `Enter` envían y `Esc` cancela, salvo con el foco en un campo de texto u otro control, o con un diálogo abierto.
  - **Audio del navegador:** un solo `AudioContext`. Se graba a la frecuencia del equipo y se remuestrea a 16 kHz al enviar.
- Motivo: menos espera hasta la primera frase y un comportamiento predecible cuando se cruzan órdenes, resumen y trabajos de fondo.
- Límite aceptado: con dos pestañas del dashboard abiertas, las dos hablan.

### D-108 · Arreglos de la revisión de la UI (fase 6)
2026-12-23 · Decidió: Claude (el usuario pidió revisar la UI) · Estado: vigente
- Decisión:
  - la esfera nunca se encoge por el texto de la respuesta;
  - en pantallas angostas la esfera va primero, porque lleva el micrófono, y la barra de órdenes queda fija abajo;
  - las vistas "Summary" e "Inbox cleanup" tienen un ancho máximo, y "Summary" usa dos columnas y estados legibles;
  - los textos de los paneles usan el mismo formato (los TO-DOs, en D-110).

### D-109 · Tipografía del dashboard
2026-12-23 · Decidió: usuario · Estado: vigente
- Decisión: Saira para el nombre, los títulos y lo que dice Jarvis; IBM Plex Sans para los textos y controles. Las dos son de licencia abierta (OFL) y se sirven desde la PC (`@fontsource`), nunca desde internet, porque la CSP es `default-src 'self'`.
- Alternativas vistas: Newsreader con Hanken Grotesk y Red Hat Display con Red Hat Text.

### D-110 · Los TO-DOs se manejan con botones y deslizando
2026-12-23 · Decidió: usuario (dirección) y Claude (detalle) · Estado: vigente
- Decisión:
  - **Sin casilla.** Cada TO-DO tiene un botón que alterna "Start" y "Pause", y otro "Finish". Uno terminado sin sincronizar muestra "Reopen", que vuelve al estado que tenía en Notion (D-062).
  - **Deslizar:** hacia la derecha termina y hacia la izquierda comienza (o pausa si ya está en curso). Al deslizar aparece el color y el nombre de la acción, y solo se aplica al soltar pasado el umbral. Los botones hacen lo mismo, para teclado y lector de pantalla.
  - **Etiquetas:** el mismo formato para todas, con un color por estado, y puede haber varias a la vez: "Overdue" (rosa), "In progress" (cian), "Finished" (verde), "To sync" (ámbar). Un pendiente sin más no lleva etiqueta.

### D-111 · Todas las tarjetas de Actions usan el mismo formato
2026-12-23 · Decidió: usuario (dirección) y Claude (detalle) · Estado: vigente
- Decisión: Cada dato va en su línea, en este orden: qué hizo Jarvis (etiqueta), asunto, remitente y motivo; debajo, el estado y los botones. Las que esperan una decisión usan el mismo formato, con la etiqueta en ámbar, van primero y llevan sus botones juntos en una fila debajo de "Waiting for your decision".

### D-112 · La barra para escribir está oculta hasta que se pide
2026-12-23 · Decidió: usuario · Estado: vigente · Precisa: D-021
- Decisión: El dashboard abre sin la barra. Se muestra con el botón "Type an order" o la tecla `/`, y se oculta con "Hide" o `Esc`. Sigue abierta entre órdenes hasta que se oculta. La barra de cuota queda siempre visible.

### D-113 · Latencia y disco de la voz; se queda Whisper `small`
2026-12-23 · Decidió: Claude (según D-104) · Estado: vigente
- Medición en esta PC (CPU, sin GPU), con una orden corta en inglés dicha por una voz sintética:

| Qué | Resultado |
| --- | --- |
| Transcribir (en el dashboard, 3 pasadas) | 3.6 a 4.2 s |
| Sintetizar la primera frase | 1.6 a 2.4 s |
| Desde enviar hasta oír la primera frase, sin contar al cerebro real | 5.4 a 6.8 s |
| Cargar los modelos al arrancar | 5 a 7 s |
| Disco de `models/` en uso | 802 MB (`whisper-small` 464, `kokoro` 338) |

- Con el cerebro real (Reviewer, staging, órdenes de solo lectura), desde enviar hasta oír la primera frase: 5.7 a 6.6 s con la sesión ya iniciada y 12 s en la primera orden tras arrancar. Hubo picos sin causa determinada, con poca memoria libre en la PC. Detalle en `tools/qa-analysis/reports/phase6-2026-12-23.md`.

- Comparación (`scripts/voice_eval.py`, 5 frases):

| Modelo | WER medio | Frases exactas | Latencia media |
| --- | --- | --- | --- |
| `small` | 0.000 | 5 de 5 | 2.82 s |
| `small.en` | 0.040 | 4 de 5 | 2.76 s |

- Decisión: se queda `small`. `small.en` no transcribe mejor y su ventaja (0.06 s) no se nota. La carpeta `models/whisper-small-en/` (464 MB) no se usa y se puede borrar.

### D-114 · Grabar una orden silencia también el resumen diario
2026-12-23 · Decidió: usuario · Estado: vigente · Precisa: D-100
- Decisión: Si el resumen termina mientras el usuario graba o dicta una orden, no se lee en voz alta, ni después. Queda en pantalla y en "View summary".

### D-115 · El micrófono es solo el icono, con ondas al hablar
2026-12-23 · Decidió: usuario (pedido), detalles: Claude · Estado: vigente · Precisa: D-105, D-107
- Contexto: Al usuario no le gusta el círculo con contorno y relleno sombreado sobre la esfera.
- Decisión:
  - Sobre la esfera se ve solo el icono, sin contorno, relleno ni desenfoque, en todos los estados. El núcleo de la esfera 3D deja de ser un disco con borde brillante (Fresnel, D-105) y queda como un resplandor difuso. Una sombra suave detrás del trazo lo mantiene legible sobre las partículas. El área de clic sigue siendo de 56 px.
  - Mientras se graba, del icono salen ondas con los colores de la esfera (`--jv-primary` y `--jv-secondary`), más grandes y visibles cuanto más fuerte se habla.
  - ⓧ sigue el mismo estilo: solo el icono.
  - El anillo de foco se mantiene, solo al navegar con teclado (accesibilidad).
  - Con `prefers-reduced-motion`, las ondas son un anillo fijo cuya opacidad sigue el volumen.

### D-116 · Los paneles se reparten la altura según su contenido
2026-12-23 · Decidió: usuario (pedido), detalles: Claude · Estado: vigente · Precisa: D-106
- Contexto: El reparto fijo 3:2 hacía aparecer scroll en un panel aunque al otro le sobrara espacio.
- Decisión: En pantallas anchas, cada columna reparte la altura según el contenido de sus dos paneles. Si los dos caben, ninguno tiene scroll y la columna se llena en proporción 3:2. Si no caben, solo entonces hay scroll dentro de la lista, y cada panel conserva un mínimo de la columna: 45 % el de arriba y 38 % el de abajo. La página nunca tiene scroll vertical.

### D-117 · Jarvis habla cuando la respuesta completa está lista, y entonces muestra el texto
2026-12-23 · Decidió: usuario (pedido tras su prueba de voz), detalles: Claude · Estado: reemplazada por D-120 · Precisa: D-107
- Contexto: El usuario leía la respuesta antes de oírla y el audio llegaba cortado, con pausas largas. Medido en su PC: generar un segundo de voz toma 0.35 s con el dashboard cerrado, 0.80 s con la esfera 3D en pantalla y unos 2.2 s en su prueba, con el cerebro trabajando a la vez. Hablar frase por frase no puede ser continuo.
- Decisión:
  - **Respuestas:** se genera todo el audio antes de empezar. Mientras tanto no se muestra el texto: la esfera sigue en "thinking" y el subtítulo dice "Preparing the answer…". Al estar listo, aparece el texto completo y suena sin pausas.
  - **Textos largos** (más de 600 caracteres, como el resumen diario): empiezan cuando lo ya generado alcanza para que el resto llegue a tiempo, según la velocidad medida en ese momento y con margen. Esperar el audio completo del resumen tomaría minutos.
  - **Nunca se pierde el texto:** en silencio, sin voz, con un fallo, al pulsar ⓧ o `Esc`, o tras 45 s de espera, se muestra de inmediato.
  - **Trozos:** el texto se pide en trozos de hasta 400 caracteres cortados al final de una frase, no frase por frase.
  - **Esfera:** baja a 20 cuadros por segundo mientras piensa o prepara la voz, para dejarle CPU.

### D-118 · Una orden que pide datos frescos espera a que lleguen
2026-12-23 · Decidió: usuario (pedido tras su prueba de voz), detalles: Claude · Estado: vigente · Precisa: D-048, D-057
- Contexto: Al preguntar por las noticias con la caché vacía, Jarvis pedía el Refresh y respondía que preguntara después. Los titulares llegaron 18 s más tarde.
- Decisión: Cuando una orden pide `news_refresh`, `todos_refresh` o `mail_triage`, esa misma orden espera: termina el primer turno del cerebro, corre la lectura y el cerebro responde en un segundo turno con los datos nuevos. El texto del primer turno posterior al pedido no se muestra ni se dice. Hay una sola espera por orden; si la lectura falla, Jarvis lo dice y responde con lo que tenga. Sigue habiendo una orden a la vez (D-048), y cuándo pedir datos frescos no cambia (D-057). El botón Refresh y el resumen diario siguen igual.
- Motivo: es el mismo resultado que un subagente que lea y avise, sin abrir otra sesión ni gastar más contexto.

### D-119 · El subtítulo desaparece solo y no toca los paneles
2026-12-23 · Decidió: usuario (pedido), detalles: Claude · Estado: vigente · Precisa: D-107
- Decisión: La respuesta se desvanece 20 s después de que Jarvis termina de hablar. Sin voz, el tiempo depende del largo: de 20 a 90 s. No desaparece mientras el cursor o el foco están encima. Los errores se quedan hasta la siguiente orden. El subtítulo es más angosto y deja al menos 32 px a cada panel.

### D-120 · Jarvis habla frase por frase y el texto aparece con cada frase
2026-12-23 · Decidió: usuario (segunda prueba de voz), detalles: Claude · Estado: vigente · Reemplaza a: D-117 · Precisa: D-107
- Contexto: Con D-117 las noticias tardaron más de 2 minutos en sonar y el límite de 45 s mostró el texto mucho antes. En su PC, 20 s de audio tardaron entre 27 y 75 s. Medido después: un trozo de 400 caracteres usa 1.8 GB de memoria y su primer audio tarda 11 s; frase por frase usa 1.0 GB y tarda de 0.9 a 1.5 s, con la misma velocidad total. El servidor había llegado a 4.2 GB reservados y Windows lo tenía casi todo fuera de la RAM.
- Decisión:
  - **Voz:** se genera y suena frase por frase, en una cola. Empieza con la primera frase lista; si la generación va lenta, junta algo de ventaja, pero no espera más de 4 s. Hay una pausa corta entre frases y una más larga entre párrafos. La velocidad por defecto baja de 1.0 a 0.9.
  - **Texto:** cada frase aparece cuando empieza a sonar. La actual se ve clara y las anteriores quedan en gris, como la letra de una canción. Todo se desvanece según D-119.
  - **Nunca aparece el texto antes que la voz**, salvo en silencio, sin voz, con un fallo o al detenerla. Ya no hay límite de 45 s: si la voz tarda, un botón ofrece mostrar el texto.
  - **Esfera:** sigue a 20 cuadros por segundo mientras piensa o prepara la voz (de D-117).

### D-121 · Mientras trabaja, Jarvis lo dice, suena y muestra qué hace
2026-12-23 · Decidió: usuario · Estado: vigente (el sonido cambia en D-124)
- Decisión:
  - **Frase de espera:** si la respuesta no llega enseguida, Jarvis dice algo corto según lo que consulta ("Let me check your calendar."). Son frases fijas, preparadas de antemano.
  - **Sonido de espera:** después, notas sueltas y suaves con silencio entre ellas, hasta que Jarvis habla (el usuario pidió algo más suave que el primer sonido, dos tonos continuos). Solo en órdenes y en el resumen diario, nunca con los botones Refresh. "Mute" lo apaga.
  - **Etiqueta bajo la esfera:** dice en palabras simples qué hace: pensar, consultar algo concreto o preparar la respuesta. El servidor informa el paso en las lecturas de una orden y del resumen.

### D-122 · Jarvis interpreta los datos; el resumen baja a 150–220 palabras
2026-12-23 · Decidió: usuario · Estado: vigente · Precisa: D-095
- Decisión: Jarvis no lee listas campo por campo: agrupa, cuenta, relaciona, prioriza y dice por dónde empezar ("Three tasks are overdue: A, B and C. Two of them belong to the same project."). Nunca inventa nada que no esté en los datos. El resumen diario pasa de 300–450 a 150–220 palabras (de 1 a 1.5 minutos), con las mismas cinco secciones en orden. El detalle completo sigue en "View summary".

### D-123 · La voz usa menos memoria y sigue en el procesador
2026-12-23 · Decidió: Claude (mediciones en esta PC) · Estado: vigente · Precisa: D-104, D-113
- Contexto: El servidor reservaba de 3.3 a 4.2 GB en una PC de 16 GB con poca memoria libre y el disco al 99 %.
- Medido:

| Qué | Memoria reservada | Velocidad |
| --- | --- | --- |
| Whisper `small`, como estaba | 2.7 GB | 3.0 a 3.4 s por orden |
| Whisper `small`, con `CT2_USE_MKL=0` | 0.7 GB | 3.2 a 3.8 s; WER 0 en 5 de 5 frases |
| Kokoro devolviendo la memoria de cada frase | 0.76 GB en lugar de 0.99 | igual |

- Decisión: MKL apagado en CTranslate2 y sesión de Kokoro que devuelve la memoria tras cada frase.
- Tarjeta gráfica (RTX 3050), descartada por ahora: con DirectML funciona tras adaptar el modelo, pero cada largo de frase nuevo se vuelve a preparar y tarda casi lo mismo que el procesador (de 1.6 a 2.1 s contra 1.8 a 2.4 s). CUDA no se probó: son 862 MB de descarga.

### D-124 · El sonido de espera es un ritmo de tres notas
2026-12-28 · Decidió: usuario (comparó cinco opciones) · Estado: vigente · Precisa: D-121
- Contexto: El primer sonido (dos tonos continuos) molestaba por fuerte. El segundo (notas sueltas cada 3 s) era demasiado lento y no daba la sensación de que algo está cargando.
- Decisión: tres notas cortas que suben y una pausa breve, como los puntos de "escribiendo…", en un bucle de 1.17 s y unos 6 dB por debajo del primer sonido. No cambia cuándo suena ni que "Mute" lo apaga.

### D-125 · Palabra de activación: "Hey Jarvis", cambiable
2026-12-28 · Decidió: usuario · Estado: vigente
- Decisión: se hace antes de la fase 7. La frase es "Hey Jarvis", con un diseño que permita cambiarla. Funciona solo con el dashboard abierto. Al terminar la respuesta, Jarvis escucha unos segundos más sin repetir la frase. Interruptor apagado por defecto e indicador visible.

### D-126 · La escucha usa el micrófono sin filtros y un umbral de 0.8
2026-12-28 · Decidió: Claude (medido con la voz del usuario) · Estado: vigente · Precisa: D-125
- Contexto: prueba inicial del plan 6B con los modelos de openWakeWord, en esta PC y con parlantes.
- Medido:

| Qué | Resultado |
| --- | --- |
| La frase, con cancelación de eco y supresión de ruido | 20 de 20 (0.884 la más baja) |
| Encima de la voz de Jarvis, con los dos filtros | 5 de 10 y 8 de 10 con umbral 0.5; 3 y 6 con 0.8 |
| Encima, solo con cancelación de eco | 7 de 10 |
| Encima, sin filtros | 9 de 10, con 0.5 y con 0.8 |
| Jarvis solo, 5 min con filtros y 1 min sin ellos | ninguna activación; máximo 0.014 y 0.159 |
| Ambiente, 30 min de audio con filtros | una activación (0.994); el usuario confirma que alguien dijo la frase |
| Ambiente, otros 30 min con filtros, a 48 kHz y con la pestaña oculta | ninguna activación; máximo 0.286 |
| Pestaña oculta, unos 20 min | sin huecos mayores de 0.2 s |
| Audio perdido con un `AudioContext` a 16 kHz | del 15 % al 34 % |
| Audio perdido a la frecuencia del equipo (48 kHz) | nada |
| Procesador, en la prueba | de 6.4 % a 7.9 % de un núcleo |
| Procesador, en el servidor de Jarvis (`wake_eval.py`) | 0.3 % en silencio y 2.2 % con voz: los modelos solo corren cuando hay voz, sin perder detecciones |
| "Hey Travis" con voces sintéticas | hasta 0.77 |

- Decisión:
  - **Micrófono:** sin cancelación de eco, supresión de ruido ni ganancia automática mientras el interruptor está encendido. Con la cancelación, las dos primeras frases de cada tanda puntuaron casi 0.
  - **Umbral:** 0.8, configurable.
  - **Frecuencia:** se captura a la del equipo y se remuestrea a 16 kHz en la página.
- Pendiente: 30 min de ambiente sin filtros, con el Jarvis real (cierre del plan 6B).
