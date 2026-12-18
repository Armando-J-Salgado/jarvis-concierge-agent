# Handoff

> Contexto para retomar el trabajo si se agota la cuota (5 h o semanal), al pausar o al terminar una sesión con trabajo pendiente (D-023).
> Solo lo escribe el Orchestrator. Es un solo archivo y se sobrescribe cada vez. Cuando no hay nada pendiente, contiene únicamente la línea de estado vacío.

## Handoff — 2026-12-18 00:40
- Motivo: pausa (el usuario la pidió; la statusline ya no mostraba la cuota en tiempo real: último dato 52 % / 25 % a las 00:25 UTC)
- Fase y feature en curso: fase 2 · "Proyectos de Notion: crear, finalizar y eliminar con propuesta" (implementada, smoke real OK, **sin PR**)
- Rama y último commit: `feature/proyectos-notion` (local y en origin tras este handoff) · ver `git log -1`
- Hecho:
  - Features 2 (#26), 3 (#27) y 4 (#28) mergeadas a `development`.
  - Feature 5: Coder entregó; el Orchestrator corrigió el filtro de ToolSearch en exacto (acepta `max_results`, D-061). Verificadores en verde (1455 tests).
  - Smoke real en staging de la feature 5: crear proyecto por orden (create-pages + tablero create-view), crear un TO-DO por orden, finalizar (acción deshacible) → propuesta de borrado → aceptar (2 páginas a la papelera) → deshacer (restore) y deshacer finalizar. Forma del borrado confirmado capturada: `{"results": [{"id", "url", "title"}, ...], "note": "<texto>"}`.
  - Decisiones nuevas: D-059 (en exacto se ejecuta el input autorizado), D-060 (Refresh por vistas guardadas "Jarvis · Open"; `rows`/`sql` comparten un cupo del workspace), D-061 (ToolSearch `select:` en exacto solo para herramientas del lote).
- A medias: nada en código. En el sandbox queda "Jarvis Smoke Project" (restaurado, estado Finished) con su "Smoke task": se puede dejar o borrar a mano.
- Siguiente paso concreto:
  1. Comprobar la cuota (`.claude/state/quota.json`; si la statusline no actualiza, pedir el dato al usuario).
  2. gitleaks, PR de `feature/proyectos-notion` a `development` (cuerpo con `--body-file`: PowerShell 5.1 rompe `--body` con comillas), CI y merge. En el PR: el lector de `notion-delete-pages` puede pasar a usar la forma capturada (hoy falla cerrado); anotar como mejora para el Coder o hacerlo en la feature 7.
  3. Pendiente menor para el Coder: Haiku intenta ToolSearch también en lotes de solo lectura (rechazos inocuos que gastan turnos); revisar la instrucción exacta.
  4. Feature 6 (dashboard base, frontend nuevo) y 7 (panel de TO-DOs + e2e). Luego el cierre (§ 10): crear en production la estructura de D-053 con las vistas "Jarvis · Open" y `todos_property`.
- Decisiones o dudas abiertas: confirmar con el usuario D-059, D-060 y D-061 (las tomó el Orchestrator durante los smokes; están vigentes).
- Leer primero: `IMPLEMENTATION_LEDGER.md`, `DECISIONS.md` D-059 a D-061, `docs/Plans/PHASE_2_dashboard-todos.md` §§ 7–10
- Agentes en vuelo: ninguno. Servidores de prueba: detenidos. Scripts de smoke usados (scratchpad, no versionados): flujo HTTP con token de una carpeta de datos temporal.
<!--
Plantilla (copiar al escribir un handoff y borrar la línea "Sin trabajo pendiente."):

## Handoff — <AAAA-MM-DD HH:MM>
- Motivo: cuota 5 h | cuota semanal | pausa | fin de sesión
- Fase y feature en curso: <fase> · <feature con su nombre del ledger>
- Rama y último commit: <rama> · <hash> <mensaje>
- Hecho: <lista breve>
- A medias: <qué, con archivo:línea si aplica>
- Siguiente paso concreto: <acción exacta para retomar>
- Decisiones o dudas abiertas: <lista; enlazar D-xxx si aplica>
- Leer primero: <archivos>
- Agentes en vuelo: <rol, qué se le pidió, si su reporte llegó o no>
-->
