# Handoff

> Contexto para retomar el trabajo si se agota la cuota (5 h o semanal), al pausar o al terminar una sesión con trabajo pendiente (D-023).
> Solo lo escribe el Orchestrator. Es un solo archivo y se sobrescribe cada vez. Cuando no hay nada pendiente, contiene únicamente la línea de estado vacío.

## Handoff — 2026-12-13
- Motivo: pausa. Hay que reiniciar Claude Code para que carguen la statusline y el hook `SessionStart` (están en `.claude/settings.json` de la rama).
- Fase y feature en curso: fase 0 · "Lectura de cuota en la statusline" (en revisión, PR #4).
- Rama y último commit: `feature/lectura-cuota` (sin mergear; reiniciar con esta rama activa).
- Hecho: D-030 aprobada; "Equipo de agentes" terminada; Coder entregó la statusline (21 tests en verde, prueba manual OK).
- A medias: verificación en sesión real (plan de la fase 0, §5).
- Siguiente paso concreto:
  1. Comprobar que la statusline muestra la cuota y que existe `.claude/state/quota.json` con `level` distinto de `unknown`.
  2. Si sale `cuota: sin datos`, capturar el payload real y ajustar `readWindow`/`readUsedPct` en `.claude/statusline/lib.mjs`; registrar el formato en `DECISIONS.md`.
  3. Si funciona: anotar el formato confirmado en `DECISIONS.md` (siguiente ID), `gh pr merge 4 --squash --delete-branch`, ledger → `terminada`, limpiar este handoff y seguir con "Comprobación de entorno".
- Decisiones o dudas abiertas: lista candidata de prohibiciones globales (se decide en el plan de la fase 1).
- Leer primero: `IMPLEMENTATION_LEDGER.md`, `.claude/statusline/README.md`.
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
