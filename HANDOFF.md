# Handoff

> Contexto para retomar el trabajo si se agota la cuota (5 h o semanal), al pausar o al terminar una sesión con trabajo pendiente (D-023).
> Solo lo escribe el Orchestrator. Es un solo archivo y se sobrescribe cada vez. Cuando no hay nada pendiente, contiene únicamente la línea de estado vacío.

## Handoff — 2026-12-19 20:10
- Motivo: pausa (el usuario pidió el handoff para empezar de lleno la fase 3 en la próxima sesión).
- Fase y feature en curso: fase 3 — Calendario y noticias · feature 1 "Capturas reales y configuración" (Orchestrator).
- Rama y último commit: `development` tras mergear `feature/plan-fase-3` (plan, D-065 a D-072, ledger y este handoff).
- Hecho:
  - Fase 2 cerrada y en `master` (#33, #36); `todos_notion` liberado en production con el límite a "Jarvis" (D-064).
  - Plan de la fase 3 escrito y **aprobado por el usuario** (`docs/Plans/PHASE_3_calendario-noticias.md`); decisiones D-065 a D-072 registradas.
  - El usuario creó a mano el calendario "Jarvis Test"; su ID quedó en `config/staging/sandbox.yaml` → `calendar_id` (archivo local, ignorado por git).
  - Capturadas con el conector de Calendar las formas reales de `list_calendars`, `list_events` (incluidos festivos de todo el día) y `create_event`/`update_event` con Meet (§ 1.2–1.3 del plan).
- A medias (feature 1, § 4 del plan):
  - En "Jarvis Test" queda el evento de prueba "Jarvis shape capture (edited)" (2026-12-21 11:00, con Meet, id `ga371dvgugqem746oslogs1dnc`). Usarlo para capturar `get_event` y luego `delete_event`.
  - Falta crear un evento recurrente en "Jarvis Test", capturar su instancia en `list_events` y borrarlo.
  - Falta la captura de `WebSearch` dentro del SDK: un Coder escribe `tools/spikes/brain/websearch_probe.py` (Haiku, guarda la forma del `tool_response` de `PostToolUse` en `tools/spikes/results/`, sin imprimir contenido) y lo corre el Orchestrator. Con la forma a la vista se confirma D-069 o se vuelve a decidir con el usuario.
  - Falta crear `config/staging/` y `config/production/` `intereses-noticias.yaml` (temas de D-066) y `calendario.yaml` (sin exclusiones), y sus ejemplos en `config/examples/`.
- Siguiente paso concreto: cargar el skill `orchestrator`, leer el plan de la fase 3 y terminar la feature 1 (capturas con el conector de Calendar, que el usuario autorizó para esta fase; luego el probe de `WebSearch`). Después, lanzar al Coder de la feature 2 en `feature/calendario-backend` con la plantilla del skill `coder`.
- Decisiones o dudas abiertas: D-069 depende de que `WebSearch` devuelva resultados estructurados en el SDK.
- Leer primero: `docs/Plans/PHASE_3_calendario-noticias.md` (§ 1.3, § 4 y § 5), `IMPLEMENTATION_LEDGER.md`, D-065 a D-072 en `DECISIONS.md`.
- Agentes en vuelo: ninguno.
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
