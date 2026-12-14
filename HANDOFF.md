# Handoff

> Contexto para retomar el trabajo si se agota la cuota (5 h o semanal), al pausar o al terminar una sesión con trabajo pendiente (D-023).
> Solo lo escribe el Orchestrator. Es un solo archivo y se sobrescribe cada vez. Cuando no hay nada pendiente, contiene únicamente la línea de estado vacío.

## Handoff — 2026-12-13 03:50
- Motivo: cuota 5 h (69 %, umbral de D-010 en 70 %; se reinicia a las 22:10).
- Fase y feature en curso: fase 1 · siguiente: "API, WebSocket de eventos y cuota" (pendiente, sin empezar).
- Rama y último commit: development · feb2d7e feat: actions registry with undo and proposals with accept/reject (#18).
- Hecho: features 1 a 4 de la fase 1 mergeadas (#15 configuración y almacén, #16 filtro, #17 cerebro con prueba real, #18 acciones). D-052 registrada; D-049 corregida (exact no se salta reglas ni perfil).
- A medias: nada.
- Siguiente paso concreto: con la cuota < 70 %, crear `feature/api-eventos` desde `development`, poner la feature en `en curso` y lanzar al Coder con el plan § 8. Incluir en el prompt: `publish` opcional en `ActionsRegistry` para acciones nuevas (`done`/`pending`); conectar `ActionsService.publish`, `on_executed=registry.record_executed` y `jarvis_created_events=registry.is_jarvis_event`; cola FIFO (D-048); seguridad D-046 (Host/Origin, token por arranque); eventos sin contenido (D-050); mensajes en inglés (D-051).
- Decisiones o dudas abiertas: ninguna pendiente del usuario. En la feature 6 el usuario aprueba `backend/runtime/SYSTEM.md` (personalidad, en inglés).
- Leer primero: IMPLEMENTATION_LEDGER.md, docs/Plans/PHASE_1_nucleo-backend.md § 8, backend/src/jarvis/actions/README.md, backend/src/jarvis/brain/README.md.
- Agentes en vuelo: ninguno.
- Nota: en PowerShell 5.1 no editar `.md` con `Get-Content -Raw` + `WriteAllText` (lee UTF-8 sin BOM como ANSI y daña las tildes); usar las herramientas de edición.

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
