# Fase 0 — Entorno y equipo de agentes · Plan de implementación

Fecha: 2026-12-13 · Estado: borrador para aprobación · Plan general: `docs/Plans/GENERAL_PLAN.md` (decisiones D-001 a D-028)

**Objetivo de la fase:** dejar el entorno verificado, el equipo de agentes funcionando, el CI con security gate protegiendo `development` y `master`, y resueltas las incógnitas técnicas del cerebro y de la voz. Todo eso antes de escribir código de producto.

**Terminada cuando** (del plan general):
1. `tools/env-check.ps1` pasa.
2. El spike del cerebro tiene una conclusión escrita en `DECISIONS.md`: Agent SDK o CLI.
3. El CI corre en verde, y el security gate falla con un secreto de prueba y pasa sin él.
4. El Orchestrator ya instanció al menos una vez a cada rol con su plantilla.
5. El ledger reflejó en vivo el avance de la fase.

---

## 1. Features de la fase y orden

Cada feature se trabaja en su propia rama `feature/<rama>` creada desde `development`. Las features 1 a 7 se mergean sin CI, porque el CI llega con la feature 8; desde ahí rige la branch protection.

| # | Feature (nombre para el ledger) | Rama | Quién la hace | Depende de |
| --- | --- | --- | --- | --- |
| 1 | Documentos base del equipo | `feature/docs-base` | Orchestrator | — |
| 2 | Equipo de agentes (agentes y skills) | `feature/equipo-agentes` | Orchestrator | 1 |
| 3 | Spike del cerebro: SDK o CLI, conectores, bloqueo y cuota | `feature/spike-cerebro` | Orchestrator | 1 |
| 4 | Lectura de cuota en la statusline | `feature/lectura-cuota` | Coder | 2 |
| 5 | Comprobación de entorno | `feature/env-check` | Coder | 2 |
| 6 | Esqueleto del backend (uv, Python 3.12, linters) | `feature/backend-base` | Coder | 2, 5 |
| 7 | Spike de voz: Whisper y Kokoro en Windows | `feature/spike-voz` | Coder escribe, Orchestrator interpreta | 2 |
| 8 | CI con security gate, gitleaks local y protección de ramas | `feature/ci-seguridad` | Coder escribe, Orchestrator aplica la protección | 6 |
| 9 | Carpeta de QA (`tools/qa-analysis`) | `feature/qa-analysis` | Coder | 8 |
| 10 | Cierre de la fase: Reviewer, decisiones y PR a `master` | — | Orchestrator y Reviewer | todas |

**Por qué este orden:**
- Las features 1 y 2 son diseño (reglas, prompts y protocolos), y ese trabajo le toca al Orchestrator según el rol definido.
- El spike del cerebro (3) va temprano porque, si los conectores no fueran visibles, cambiaría la premisa del proyecto.
- El Coder entra cuando ya existen sus definiciones (2). Así la fase 0 cumple su propio criterio: cada rol se instancia al menos una vez.

**Pruebas en esta fase:** D-013 (TDD) aplica a todo el código con un runtime testeable: el script de cuota con `node --test` y el backend con `pytest`. Los scripts PowerShell de herramientas (env-check, gitleaks, protección de ramas) se validan ejecutándolos, y su salida queda en el reporte del Coder. No se introduce Pester.

---

## 2. Feature 1 — Documentos base del equipo

**Archivos que se crean**

```
CLAUDE.md
GLOSSARY.md
DECISIONS.md
IMPLEMENTATION_LEDGER.md
HANDOFF.md
README.md
.gitignore
backend/README.md          (solo propósito; el contenido llega en la feature 6)
frontend/README.md         (solo "se crea en la fase 2")
tools/README.md            (índice de herramientas)
```

### 2.1 `CLAUDE.md` (reglas generales para agentes; D-018)

Debe ser corto: lo cargan todas las sesiones, incluidos los subagentes. Secciones:

1. **Qué es el proyecto** (3 líneas) y enlaces al diseño, al plan general y al plan de la fase activa.
2. **Orden de lectura al iniciar:** `HANDOFF.md` (si tiene contenido) → `IMPLEMENTATION_LEDGER.md` → plan de la fase activa → los `README.md` de las carpetas que se van a tocar.
3. **Roles:** la sesión principal es el Orchestrator y carga el skill `orchestrator`. Los subagentes son `coder`, `context-manager` y `reviewer` (`.claude/agents/`).
4. **Reglas fijas:**
   - Idioma (D-014): docs en español; código, comentarios y commits en inglés.
   - Commits con Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `test:`, `ci:`).
   - Git (D-005 y D-024): solo el Orchestrator hace push, abre PRs y mergea. El Coder solo hace commits locales en la rama que se le indica.
   - Nadie hace push directo a `development` ni a `master`.
   - Ledger y handoff (D-022 y D-023): solo los escribe el Orchestrator.
   - Toda carpeta con código tiene `README.md`, y quien la cambia lo actualiza (D-020).
   - Comunicación según `GLOSSARY.md`.
   - Una decisión nueva que guíe el desarrollo va a `DECISIONS.md` con el siguiente ID libre.
5. **Seguridad en las sesiones de desarrollo:**
   - Los conectores de claude.ai (Gmail, Calendar, Notion) solo los usa el Orchestrator y solo cuando el usuario lo pide.
   - En desarrollo está prohibido enviar, reenviar o responder correos y borrar algo de forma definitiva.
   - Nunca se commitea `.env`, `models/`, `.claude/state/` ni los resultados de los spikes.
6. **Comandos frecuentes** (se van completando por fase): `uv run pytest`, `uv run ruff check`, `uv run pyright`, `tools/ci/gitleaks.ps1`, `tools/env-check.ps1`.

### 2.2 `GLOSSARY.md`

Tiene dos partes.

**A. Reglas de comunicación**
- Al reportar avance se nombra la **funcionalidad visible**, no un identificador.
  - ✅ "Ya funciona deshacer en la papelera de Gmail."
  - ❌ "La tarea F1 está terminada."
- Las decisiones se citan con el ID **y** su nombre corto: "según D-012 (pruebas con FakeBrain)…".
- Los estados del ledger se usan exactamente: `pendiente`, `en curso`, `en revisión`, `terminada`.
- Si algo falla, se dice qué falló, con qué evidencia y qué se propone. No se usan eufemismos.
- Los términos de esta lista se usan siempre con el mismo nombre. No se inventan sinónimos.

**B. Diccionario:** tabla con Término · Significado · No confundir con.

| Grupo | Términos |
| --- | --- |
| Producto | Jarvis, dashboard, panel (Acciones, TO-DOs, Noticias, Fechas), esfera, barra de cuota, barra de órdenes, subtítulo |
| Capacidades | resumen diario, refresh, triage, limpieza inicial, simulacro, lote, cola local (de TO-DOs), sincronización |
| Acciones | acción ejecutada (trae deshacer), acción propuesta (trae aceptar/rechazar), deshacer |
| Correo | importante, informativo, basura, dudoso, regla de correo |
| Configuración | `fuentes-notion`, `reglas-correo`, `intereses-noticias` |
| Arquitectura | cerebro (Brain), FakeBrain, conector, filtro de herramientas, prohibición global, perfil de contexto, skill de runtime frente a skill del equipo |
| Equipo y proceso | Orchestrator, Coder, Context manager, Reviewer, fase, feature, ledger, handoff, grilling, spike, smoke, security gate, cuota (ventana de 5 h y semanal) |
| Ambientes | perfil (`staging` / `production`), sandbox, liberación (de una capacidad en production), rama estable (`master`) frente a rama de integración (`development`) |

### 2.3 `DECISIONS.md`

- Un encabezado explica el formato: cada decisión tiene ID, título corto, fecha, quién decidió (usuario, Claude aprobado o resultado de spike), contexto en 1 o 2 líneas, la decisión y su estado (`vigente`, `reemplazada por D-xxx`).
- Se cargan D-001 a D-028 desde el plan general. D-002 se redacta completa (las 4 fechas de los TO-DOs).
- Hay una sección vacía, "Resultados de spikes", que llenan las features 3 y 7.

### 2.4 `IMPLEMENTATION_LEDGER.md` (D-022)

```markdown
# Ledger de implementación

Fase activa: 0 — Entorno y equipo de agentes · Plan: docs/Plans/PHASE_0_entorno-y-agentes.md
Inicio: 2026-12-13 · Última actualización: <fecha hora> · Cuota 5 h / semanal: <x % / y %>

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| Documentos base del equipo | en curso | Orchestrator | feature/docs-base | — | … | … |
| … (una fila por cada feature de la sección 1) | pendiente | … | … | … | … | … |

## Bloqueos y dudas abiertas
- (ninguno)
```

Al cerrar la fase se reemplaza por la plantilla vacía: los encabezados sin filas y el texto `Fase activa: ninguna`.

### 2.5 `HANDOFF.md` (D-023)

Plantilla con estos campos: fecha y hora · motivo (cuota 5 h, cuota semanal, pausa o fin de sesión) · fase y feature en curso · rama y último commit · estado del trabajo (qué está hecho, qué está a medias, con archivo:línea si aplica) · siguiente paso concreto · decisiones o dudas abiertas · archivos que hay que leer primero · agentes en vuelo (si había uno corriendo y qué se le pidió).

Cuando no hay nada pendiente, el archivo solo dice: `Sin trabajo pendiente.`

### 2.6 `.gitignore`

```
# Python
.venv/
__pycache__/
*.pyc
.pytest_cache/
.ruff_cache/
# Node
node_modules/
dist/
# Local data and secrets
.env
.env.*
models/
.claude/state/
.claude/settings.local.json
tools/spikes/results/
tools/qa-analysis/artifacts/
*.log
sbom*.json
```

### 2.7 `README.md` raíz

Dice qué es Jarvis (2 párrafos), el estado actual (fase 0) y enlaces a los docs. Por ahora no tiene instrucciones de uso; esas llegan en la fase 7.

---

## 3. Feature 2 — Equipo de agentes

**Archivos**

```
.claude/
├── settings.json
├── agents/
│   ├── coder.md
│   ├── context-manager.md
│   └── reviewer.md
└── skills/
    ├── orchestrator/SKILL.md
    ├── coder/SKILL.md
    ├── context-manager/SKILL.md
    └── reviewer/SKILL.md
```

**Reparto (D-011):**
- **El agente** (`.claude/agents/*.md`) fija el modelo, las herramientas y las **capacidades permanentes**: cómo trabaja siempre y el formato de su reporte.
- **El skill** (`.claude/skills/<rol>/SKILL.md`) es para el Orchestrator: cuándo instanciar ese rol y la **plantilla de prompt** con la estructura ROL · OBJETIVOS · ALCANCE · REQUISITOS TÉCNICOS · REQUISITOS FUNCIONALES · NFRs · NOTAS O CONTEXTO.
- El prompt concreto solo lleva lo **contextual**: qué hacer esta vez. Nunca repite lo que ya dice el agente.

### 3.1 Agentes

Frontmatter (verificar el formato exacto con la documentación de Claude Code al implementar):

```yaml
# coder.md
---
name: coder
description: Implements one step of an approved plan with TDD. Use only when the Orchestrator hands over a plan step.
model: haiku
tools: Read, Write, Edit, Glob, Grep, Bash, PowerShell
---
```

| Agente | `model` | `tools` | Capacidades permanentes (cuerpo del archivo) |
| --- | --- | --- | --- |
| `coder` | `haiku` | Read, Write, Edit, Glob, Grep, Bash, PowerShell | **Ciclo TDD:** test que falla → código mínimo → refactor. Sigue el plan y las decisiones al pie de la letra; si algo es ambiguo o contradice una decisión, **se detiene y lo reporta**, no lo improvisa. Entrega solo con los verificadores en verde (D-013) y pega su salida. Actualiza el `README.md` de las carpetas que tocó. Hace commits locales en la rama indicada; nunca cambia de rama, nunca hace push y no toca el ledger, el handoff ni `DECISIONS.md`. **Reporte:** archivos cambiados · tests y linters con su salida resumida · desvíos del plan · dudas · commits. |
| `context-manager` | `haiku` | Read, Glob, Grep, Bash (solo lectura: `git log`, `git diff`, `ls`), Edit, Write | **Modo búsqueda** (por defecto): (1) archivos citados en el prompt → (2) `README.md` de las carpetas relevantes y docs (`docs/`, `DECISIONS.md`, `GLOSSARY.md`) → (3) solo el código estrictamente necesario, por fragmentos (Grep y lectura con offset), nunca archivos enteros sin motivo. No edita nada. **Modo limpieza** (solo si el prompt dice `MODO: limpieza` y que lo pidió el usuario): compara los `.md` con el estado real y los actualiza; solo edita `.md`. **Reporte:** respuesta directa · evidencia (`archivo:línea`) · lo que no encontró · archivos que conviene leer. |
| `reviewer` | `sonnet` | Read, Glob, Grep, Bash, PowerShell, Write (solo para su reporte) | Ejecuta las pruebas que indique el prompt (scripts de `tools/qa-analysis/`, Playwright y smoke). **No corrige código y no lanza otros agentes.** Diagnostica cada falla con pasos para reproducirla, evidencia, causa probable y severidad (bloqueante, mayor, menor). Escribe el reporte en `tools/qa-analysis/reports/<fase>-<AAAA-MM-DD>.md` siguiendo `REPORT_TEMPLATE.md` y devuelve un resumen. El navegador de Playwright por MCP es opcional para el smoke exploratorio; si se usa, sus herramientas se agregan a `tools` cuando se verifiquen sus nombres. |

> La lista explícita de `tools` excluye la herramienta Agent (los subagentes no lanzan agentes) y las herramientas de los conectores de claude.ai, que solo usa el Orchestrator.

### 3.2 Skills

**`orchestrator/SKILL.md`** es el protocolo de la sesión principal:
1. **Al iniciar:** lee `.claude/state/quota.json`; si `HANDOFF.md` tiene contenido, retoma desde ahí; lee el ledger y el plan de la fase.
2. **Antes de cada paso del plan:** vuelve a leer la cuota y aplica los umbrales de D-010.
   - Si el archivo de cuota tiene más de 15 minutos, se considera viejo: el Orchestrator le pide al usuario el dato o sigue en modo conservador.
3. **Tabla de despacho:**

   | Necesidad | Rol |
   | --- | --- |
   | Falta contexto | Context manager |
   | Paso de implementación con plan claro | Coder |
   | Cierre de fase | Reviewer |
   | Diseño, decisión o plan | el propio Orchestrator |
   | Paso trivial (menos de ~20 líneas, solo docs) | el propio Orchestrator, sin lanzar agente |

4. **Higiene de contexto:**
   - Delegar la lectura extensa al Context manager.
   - Pedir reportes resumidos.
   - No releer archivos que ya se editaron.
   - Escribir `HANDOFF.md` antes de que el contexto o la cuota se agoten.
5. **Grilling:** preguntas con 2 a 4 opciones, la recomendada primero y con su motivo, como máximo 4 por ronda. Las respuestas van a `DECISIONS.md`.
6. **Git (D-024):** ciclo feature → gitleaks local → PR → CI → merge a `development`. Para `master` pide el OK del usuario.
7. **Ledger:** se actualiza en cada cambio de estado.
8. **Integraciones:** solo a pedido del usuario.
9. **Cierre de fase:** Reviewer (o smoke manual si la cuota está entre 70 % y 90 %) → correcciones → `DECISIONS.md` y READMEs → PR a `master` → limpiar el ledger.

**`coder/`, `context-manager/` y `reviewer/` (SKILL.md):**
- **Cuándo usarlo y cuándo no** (3 o 4 líneas).
- **Qué preparar antes:** la rama ya creada (Coder); la lista de pruebas de la fase (Reviewer); la pregunta concreta (Context manager).
- **La plantilla de prompt** con las 7 secciones. Cada sección trae una guía de qué poner, redactada distinto para cada rol:
  - **ROL:** un rol senior con años de experiencia y certificaciones afines. Coder: "Senior Software Engineer, 10+ años en Python/TypeScript, prácticas TDD…". Context manager: "Senior Technical Analyst / Knowledge Engineer…". Reviewer: "Senior QA Automation Engineer, ISTQB Advanced Test Analyst, 10+ años en e2e con Playwright…".
  - **OBJETIVOS:** 1 o 2 generales y el resto específicos; 8 como máximo en total.
  - **ALCANCE:** qué entra y qué no en *esta* invocación.
  - **REQUISITOS TÉCNICOS:** solo para el Coder y el Reviewer.
  - **REQUISITOS FUNCIONALES:**
    - Coder: qué funcionalidad debe quedar usable.
    - Reviewer: qué debe probarse.
    - Context manager: qué tipo de preguntas debe poder responder su reporte.
  - **NFRs:** seguridad, documentación y resiliencia aplicables.
  - **NOTAS O CONTEXTO:** archivos, IDs de decisiones y el plan a seguir.
- **Un ejemplo completo y breve** de prompt bien hecho.

### 3.3 `.claude/settings.json`

```jsonc
{
  "statusLine": { "type": "command", "command": "node .claude/statusline/quota.mjs" },
  "hooks": {
    "SessionStart": [
      { "hooks": [ { "type": "command", "command": "node .claude/statusline/session-start.mjs" } ] }
    ]
  },
  "permissions": {
    "deny": [
      "mcp__claude_ai_Gmail__send_message",
      "mcp__claude_ai_Gmail__forward",
      "mcp__claude_ai_Gmail__reply",
      "mcp__claude_ai_Gmail__create_draft",
      "mcp__claude_ai_Gmail__update_draft"
    ],
    "allow": [ "Bash(uv run:*)", "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)" ]
  }
}
```

- Los scripts `quota.mjs` y `session-start.mjs` llegan en la feature 4. En la feature 2 solo se agrega el bloque `permissions`; `statusLine` y `hooks` se agregan junto con sus scripts.
- La lista `deny` protege también las sesiones de desarrollo (anti-meta del diseño). Los nombres de las herramientas son los que se ven hoy en la sesión; el spike del cerebro (feature 3) los confirma.

**Verificación de la feature:** el Orchestrator instancia al Context manager con su plantilla y le pregunta "¿qué decisiones rigen las pruebas y dónde se documentan?". El reporte debe citar D-012 y D-013 con su ubicación. Con eso el rol queda instanciado al menos una vez.

---

## 4. Feature 3 — Spike del cerebro (Orchestrator)

**Ubicación:** `tools/spikes/brain/`. Los scripts son desechables pero se commitean para trazabilidad. Los resultados crudos van a `tools/spikes/results/` (ignorada por Git: puede contener asuntos de correo).

**Ejecución:**
- Cada script de Python es un script de uv con dependencias inline (PEP 723) y corre con `uv run --python 3.12 <script>`.
- `CLAUDE_CONFIG_DIR` se fija dentro del script a `%USERPROFILE%\.claude-personal`.
- Antes de nada, cada script verifica que `ANTHROPIC_API_KEY` **no** esté definida. Si estuviera, el SDK cobraría por API en vez de usar la suscripción (anti-meta: costo).

```python
# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["claude-agent-sdk"]
# ///
```

**Runtime de prueba:** `tools/spikes/brain/runtime_probe/` contiene `.claude/skills/ping/SKILL.md` (un skill trivial) y un `CLAUDE.md` mínimo. Sirve para probar D-019 (el `cwd` aislado).

| # | Pregunta | Script | Cómo se prueba | Criterio de éxito |
| --- | --- | --- | --- | --- |
| S1 | ¿El SDK usa la suscripción y ve los conectores? | `sdk_probe.py` | `query()` con `cwd=runtime_probe`, `setting_sources=["project"]`, prompt "no llames herramientas; responde OK". Se captura el mensaje `system/init`: tools, servidores MCP, modelo y origen de la autenticación. | Aparecen herramientas `mcp__claude_ai_Gmail__*`, `..._Google_Calendar__*` y `..._Notion__*`, y la autenticación no es una API key |
| S2 | ¿El fallback por CLI funciona? | `cli_probe.ps1` | `claude -p "responde OK" --output-format stream-json --verbose` con `CLAUDE_CONFIG_DIR` personal y `cwd` en el runtime; se guarda el evento `init` | Igual que S1 |
| S3 | ¿Cómo se lee la cuota desde el backend? | `sdk_probe.py` y `cli_probe.ps1` | Se buscan en ambos streams eventos o campos de rate limit (`five_hour`, `seven_day`, `used_percentage`, `resets_at`) | Una ruta documentada. Si ninguna los expone, se registran alternativas para que el Orchestrator decida en la fase 1 |
| S4 | ¿Se pueden bloquear herramientas en código? | `block_probe.py` | Con `can_use_tool` (callback) se niega `mcp__claude_ai_Google_Calendar__list_events` y se pide "lista mis eventos de hoy"; luego se repite con `disallowed_tools`. En CLI: `--disallowedTools`. **Se prueba con una herramienta de lectura inofensiva, nunca con una de envío.** | La herramienta no se ejecuta en ninguna de las rutas y el modelo recibe la negativa |
| S5 | ¿El `cwd` aislado carga solo los skills de runtime? | `sdk_probe.py` | Se inspecciona la lista de skills, agentes y plugins del `init` | Aparece `ping`, y no aparecen `coder`, `reviewer` ni `orchestrator`. **Se registra qué plugins o skills del usuario se cuelan** (la cuenta personal tiene plugins instalados) y cómo excluirlos |
| S6 | ¿Los conectores responden y Notion apunta al workspace personal? | `read_probe.py` | Allowlist solo de lectura: Calendar `list_events` (hoy), Gmail `search_threads` (1 resultado, solo metadatos), Notion `notion-get-self` / `notion-get-teams` | Las 3 llamadas responden y el workspace de Notion es el personal |
| S7 | ¿Cuál es la lista real de herramientas prohibidas? | (del `init` de S1) | Se listan todas las herramientas de Gmail, Calendar y Notion | Una lista candidata de prohibiciones globales (envío, reenvío, respuesta, borradores, borrado definitivo) lista para la fase 1 |

**Entregable:** una entrada en `DECISIONS.md` → "Resultados de spikes" con la conclusión (SDK o CLI), cómo se lee la cuota, el mecanismo de bloqueo elegido, la estrategia de aislamiento del `cwd`, la lista candidata de prohibiciones y el costo en cuota del spike. Si S1 y S2 fallan, se **detiene la fase** y se abre un grilling con el usuario: está en juego la premisa del proyecto.

---

## 5. Feature 4 — Lectura de cuota en la statusline (Coder)

**Archivos**

```
.claude/statusline/quota.mjs           # statusline: reads stdin JSON, prints line, writes state
.claude/statusline/session-start.mjs   # SessionStart hook: prints quota + handoff notice
.claude/statusline/lib.mjs             # pure functions (tested)
.claude/statusline/lib.test.mjs        # node --test
.claude/statusline/README.md
```

**Contrato de `lib.mjs`** (funciones puras, TDD con `node:test`):

```js
// Extracts quota data from the statusline stdin payload. Missing fields -> null.
export function parseQuota(payload) /* -> { fiveHour: {usedPct, resetsAt} | null,
                                            sevenDay: {usedPct, resetsAt} | null,
                                            updatedAt: ISOString } */

// Applies D-010 thresholds to the 5h window and weekly usage.
export function quotaLevel(q) /* -> "normal" | "degraded" | "critical" | "unknown"
                                   normal <70, degraded 70-90, critical >90 (5h).
                                   weeklyWarning: true when sevenDay > 80. */

// One-line text for the statusline: "5h ▓▓▓░░ 42% (reinicia 18:30) · sem ▓░░░░ 18%"
export function formatLine(q, now) /* -> string */

// For SessionStart: summary + whether HANDOFF.md has pending content.
export function sessionSummary(q, handoffText, now) /* -> string; marks data older than 15 min as stale */
```

**Comportamiento**
- `quota.mjs` lee stdin, escribe `.claude/state/quota.json` (crea la carpeta si falta; escritura atómica: primero a un temporal y luego renombra) e imprime `formatLine`.
- Si el payload no trae `rate_limits`, imprime `cuota: sin datos` y escribe `{ "level": "unknown" }`. Nunca falla con excepción, porque una statusline rota no debe romper la sesión.
- `session-start.mjs` imprime `sessionSummary`. Si `HANDOFF.md` no dice `Sin trabajo pendiente.`, agrega: "HANDOFF.md tiene trabajo pendiente: léelo antes de continuar."

**Tests mínimos**
- Payload completo, payload sin `rate_limits` y payload con solo `five_hour`.
- Los umbrales en los límites exactos: 69.9, 70, 90 y 90.1.
- Aviso semanal sobre 80.
- Datos viejos (más de 15 min).
- `HANDOFF` vacío frente a `HANDOFF` con contenido.

**Verificación:** `node --test ".claude/statusline/*.test.mjs"` en verde (en Node 24, pasar la carpeta no descubre los tests). En una sesión real, la statusline muestra la cuota y `quota.json` se actualiza. El formato real del payload se confirma en ese momento; si difiere del supuesto, se ajusta `parseQuota` y se registra en `DECISIONS.md`.

---

## 6. Feature 5 — Comprobación de entorno (Coder)

**Archivo:** `tools/env-check.ps1` (PowerShell 5.1 compatible: sin `&&`, `?:` ni `??`).

| Chequeo | Cómo | Falla si | Severidad |
| --- | --- | --- | --- |
| Node | `node -v` | < 20 | error |
| npm | `npm -v` | ausente | error |
| uv | `uv --version` | ausente | error |
| Python 3.12 vía uv | `uv python find 3.12` | ausente → sugerir `uv python install 3.12` | error |
| Git | `git --version` | ausente | error |
| GitHub CLI | `gh auth status` | no autenticado | error |
| Docker | `docker info` | daemon apagado | advertencia (solo lo necesita gitleaks local) |
| Claude Code | `claude --version` | ausente | error |
| Config personal | existe `$env:USERPROFILE\.claude-personal` | no existe | error |
| API key | `$env:ANTHROPIC_API_KEY` | **está definida** | error (provocaría cobro por API) |
| Disco libre en C: | `Get-PSDrive C` | < 5 GB error; < 10 GB advertencia | según umbral |

**Salida:** una tabla con ✓, ⚠ o ✗ y un consejo por fila; código de salida 1 si hay algún error. Tiene el parámetro `-Json` para salida legible por máquina (el Reviewer lo usa).

**Verificación:** el Coder pega la salida real en su reporte.

---

## 7. Feature 6 — Esqueleto del backend (Coder)

```
backend/
├── .python-version        # 3.12
├── pyproject.toml
├── uv.lock
├── README.md
├── src/jarvis/__init__.py # __version__ = "0.0.1"
└── tests/test_package.py  # imports jarvis, asserts version string
```

**`pyproject.toml`**
- `requires-python = ">=3.12,<3.13"`.
- Sin dependencias de runtime todavía. Dependencias de desarrollo (`[dependency-groups] dev`): `pytest`, `ruff`, `pyright`.
- `[tool.ruff]`: `line-length = 100`, `target-version = "py312"`. Reglas `E, F, I, B, UP, S, SIM, RUF`; en `tests/` se ignora `S101` (assert).
- `[tool.pyright]`: `typeCheckingMode = "standard"`, `pythonVersion = "3.12"`, `include = ["src", "tests"]`.
- `[tool.pytest.ini_options]`: `testpaths = ["tests"]`.

**Verificación** (todo en verde):

```powershell
cd backend
uv sync
uv run ruff check
uv run ruff format --check
uv run pyright
uv run pytest
```

El `README.md` de `backend/` documenta estos comandos y dice que el código real llega en la fase 1.

---

## 8. Feature 7 — Spike de voz (Coder escribe, Orchestrator interpreta)

**Archivo:** `tools/spikes/voice/voice_probe.py` (script de uv, `requires-python = ">=3.12,<3.13"`, dependencias: `faster-whisper`, `kokoro-onnx`, `soundfile`).

**Pasos del script**
1. Descarga a `models/` (D-025), si faltan, el modelo Whisper `small` (CTranslate2) y el modelo y las voces de Kokoro ONNX. La URL y la versión de los archivos de Kokoro se toman de la documentación de `kokoro-onnx` y se anotan en el README del spike.
2. Sintetiza en español con `ef_dora` la frase "Buenos días. Hoy tienes tres reuniones y dos pagos pendientes." y la guarda en `tools/spikes/results/tts.wav`.
3. Transcribe ese wav con faster-whisper (`language="es"`, `compute_type="int8"`, CPU).
4. Imprime y guarda en `tools/spikes/results/voice.json`:
   - tiempo de carga de cada modelo;
   - tiempo de síntesis por segundo de audio;
   - tiempo de transcripción;
   - texto transcrito y si coincide;
   - tamaño en disco de `models/` y del entorno de uv;
   - `pip list` filtrado, para confirmar que **no** hay `torch`.

**Criterio de éxito:** instala con Python 3.12 en Windows sin PyTorch; la transcripción es reconocible; la latencia es razonable (orientativo: síntesis más rápida que tiempo real, transcripción de 5 s de audio en menos de 3 s); el disco total está dentro del presupuesto (≤ ~3 GB para el proyecto).

El Orchestrator registra el resultado en `DECISIONS.md`. Si falla, propone una alternativa (otro modelo, `base` en vez de `small`, otro runtime) y la consulta con el usuario.

---

## 9. Feature 8 — CI con security gate, gitleaks local y protección de ramas

### 9.1 `.github/workflows/ci.yaml` (D-007 y D-008)

```yaml
name: ci
on:
  pull_request:
    branches: [development, master]
  workflow_dispatch:
permissions:
  contents: read
concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true

jobs:
  tests-and-lint:            # stage 1 — fail fast
    runs-on: ubuntu-latest
    steps:
      - checkout
      - setup-uv (python 3.12)
      - backend: uv sync --locked; ruff check; ruff format --check; pyright; pytest
      - statusline: node --test ".claude/statusline/*.test.mjs"
      - frontend (only if hashFiles('frontend/package.json') != ''): npm ci; eslint; tsc --noEmit; vitest run; npm run build
  gitleaks:                  # stage 2
    needs: tests-and-lint
    steps:
      - checkout with fetch-depth: 0
      - docker run zricethezav/gitleaks:<pinned> detect --source . --redact --exit-code 1
  trivy-sbom:                # stage 3 — security gate
    needs: gitleaks
    steps:
      - checkout
      - trivy fs --format cyclonedx --output sbom.cdx.json .
      - upload-artifact sbom.cdx.json (if: always())
      - trivy fs --scanners vuln,misconfig --severity HIGH,CRITICAL --exit-code 1 --ignorefile .trivyignore .
  security-gate:             # single required check (D-036)
    needs: [tests-and-lint, gitleaks, trivy-sbom]
    if: always()
    steps:
      - fail unless all three needs results are "success"
```

**Reglas del workflow**
- Las acciones de terceros se fijan **por SHA de commit**, con la versión en un comentario. El Coder obtiene los SHAs con `gh api`, no de memoria.
- Las imágenes Docker se fijan por versión.
- El gate bloquea **cualquier** CRITICAL o HIGH, tenga o no fix (D-008).
- Trivy no escanea secretos (`--scanners vuln,misconfig`) para no duplicar el trabajo de gitleaks.
- `.trivyignore` existe con un encabezado que explica el formato obligatorio de cada excepción: `# <CVE> — motivo — fecha — revisar antes de <fecha>`.

### 9.2 `tools/ci/gitleaks.ps1` (local)

Corre `docker run --rm -v "${PWD}:/repo" zricethezav/gitleaks:<misma versión> detect --source /repo --redact`.
- Tiene el parámetro `-Staged`, para revisar solo los cambios preparados.
- Código de salida 1 si hay hallazgos.
- El Orchestrator lo corre antes de abrir cada PR.

### 9.3 `tools/ci/protect-branches.ps1`

Lo ejecuta el Orchestrator **una sola vez**, después de mergear esta feature. Con `gh api -X PUT repos/{owner}/{repo}/branches/<rama>/protection` aplica, a `development` y a `master`:
- `required_status_checks`: `strict: true` y el contexto único `security-gate` (D-036);
- `enforce_admins: true` (bloquea también los push directos del dueño);
- `required_pull_request_reviews` con `required_approving_review_count: 0` (exige PR sin aprobación, porque el dueño no puede aprobar sus propios PR);
- `allow_force_pushes: false` y `allow_deletions: false`.

El script imprime la configuración resultante (`gh api .../protection`) como evidencia.

### 9.4 Verificación de la feature

1. Este PR es el primero con CI: debe quedar en verde y mergearse.
2. Se aplica la protección y se prueba que `git push origin development` desde local es **rechazado**.
3. **Prueba del gate:**
   - Se crea la rama `test/gate-check` con un archivo que tiene un secreto falso genérico, por ejemplo `api_key = "<cadena aleatoria de alta entropía>"`. No se usan patrones de proveedores reales, para no disparar la protección de push de GitHub.
   - Se abre un PR a `development` y se confirma que `gitleaks` falla y que el merge queda bloqueado.
   - Se cierra el PR sin mergear y se borra la rama.
   - Se repite el chequeo local con `tools/ci/gitleaks.ps1` sobre un archivo temporal.

---

## 10. Feature 9 — Carpeta de QA (Coder)

```
tools/qa-analysis/
├── README.md             # how the Reviewer uses this folder; quota rule (D-010): manual smoke between 70-90 %
├── SMOKE_MANUAL.md       # template: per phase, numbered steps + expected result + ☐ result + notes
├── REPORT_TEMPLATE.md    # summary, environment, tests run, results, failures (repro, evidence, probable cause, severity), recommendation
├── run-e2e.ps1           # placeholder: prints "no e2e tests yet (phase 2)", exit 0; params: -Phase, -Headed
├── run-integration.ps1   # placeholder: prints "no integration tests yet (phase 1)", exit 0; param: -Phase
└── reports/.gitkeep
```

- Los scripts de marcador de posición definen **desde ya su interfaz** (parámetros y códigos de salida), para que las fases siguientes solo llenen el cuerpo.
- `SMOKE_MANUAL.md` se organiza por fase y, dentro de cada fase, por perfil: **staging** (lecturas y escrituras sobre el sandbox) y **production** (solo lecturas, salvo capacidades liberadas; D-027 y D-028). La fase 0 no tiene sandbox todavía, así que su sección es única: correr env-check, ver la cuota en la statusline, confirmar que el push directo es rechazado y revisar el último run del CI.

---

## 11. Feature 10 — Cierre de la fase

1. El Orchestrator lee la cuota.
   - **Menos de 70 %:** instancia al Reviewer con su plantilla. Alcance: env-check (`-Json`), `node --test` de la statusline, validez del frontmatter de los agentes y skills, último run del CI (`gh run list`), configuración de protección (`gh api`), coherencia de `DECISIONS.md` con los resultados de los spikes y existencia de todos los archivos de esta fase.
   - **Entre 70 % y 90 %:** el usuario sigue `SMOKE_MANUAL.md`, sección de la fase 0.
2. Las fallas se corrigen con un nuevo ciclo del Coder.
3. `DECISIONS.md` queda al día con los resultados de los dos spikes y cualquier decisión nueva.
4. El PR de `development` a `master` se abre con un resumen de la fase y espera **el OK del usuario** (D-024).
5. El ledger se limpia a la plantilla vacía y `HANDOFF.md` queda en `Sin trabajo pendiente.`
6. El Orchestrator propone empezar el plan de la fase 1, `PHASE_1_nucleo-backend.md`, que ya incorpora la conclusión del spike.

---

## 12. Riesgos de esta fase

| Riesgo | Señal | Respuesta |
| --- | --- | --- |
| El SDK no ve los conectores | S1 falla | Se usa la ruta CLI (S2). Si ambas fallan: se detiene la fase y se hace grilling |
| La cuota no es accesible desde el backend | S3 sin datos | Fase 1 con alternativas: leer el `quota.json` de la statusline como degradación, o consultar al usuario |
| Plugins de la cuenta personal se cuelan en el runtime | S5 | Se configura `setting_sources` o se usa un `CLAUDE_CONFIG_DIR` dedicado para el runtime (decisión del Orchestrator con el usuario) |
| La voz no instala en 3.12 / Windows | S7 de voz falla | Modelo o runtime alternativo y registro en `DECISIONS.md` |
| El formato del payload de la statusline difiere | `parseQuota` sin datos en una sesión real | Se ajusta el parser y se registra |
| El gate HIGH/CRITICAL bloquea por imágenes o dependencias upstream | `trivy-sbom` falla sin cambio propio | Excepción en `.trivyignore` con formato obligatorio y entrada en `DECISIONS.md` |
| Haiku no sigue bien la plantilla | El reporte del Coder sale incompleto o se desvía | Ajustar el agente o el skill (es trabajo del Orchestrator) y registrar el aprendizaje en `CLAUDE.md` si es una regla general |

---

## 13. Costo estimado en cuota

| Actividad | Costo |
| --- | --- |
| Features 1, 2 y 3 (Orchestrator, Opus) | La mayor parte del gasto de la fase |
| Coder (Haiku) en las features 4 a 9 | Bajo |
| Spike del cerebro | Unas 6 consultas cortas a la cuenta personal |
| Reviewer (Sonnet) | Una sola corrida al cierre |

Con un uso normal, la fase debería caber en una o dos ventanas de 5 h. `HANDOFF.md` cubre el corte entre ventanas.
