# Handoff

> Contexto para retomar el trabajo si se agota la cuota (5 h o semanal), al pausar o al terminar una sesión con trabajo pendiente (D-023).
> Solo lo escribe el Orchestrator. Es un solo archivo y se sobrescribe cada vez. Cuando no hay nada pendiente, contiene únicamente la línea de estado vacío.

## Handoff — 2026-12-16 23:10
- Motivo: pausa (el usuario se fue; pidió dejar el plan publicado sin empezar la implementación)
- Fase y feature en curso: fase 2 · el plan está terminado y aprobado; la siguiente feature es "Lectores reales de Notion y `fuentes-notion` v2" (pendiente, sin empezar)
- Rama y último commit: `development` con el PR del plan mergeado (ver el ledger)
- Hecho: plan de la fase 2 aprobado; D-053 a D-058 en `DECISIONS.md`; sandbox de Notion listo (los IDs están en `config/staging/sandbox.yaml` → `notion_root`; el resto se lee con `notion-fetch` de la raíz)
- A medias: nada
- Siguiente paso concreto: crear `feature/notion-lectores` desde `development`, cargar el skill `coder` y lanzar al Coder con la § 4 del plan (Feature 2)
- Decisiones o dudas abiertas: la forma del borrado confirmado en Notion sigue sin capturar (se captura en el cierre de la fase)
- Leer primero: `IMPLEMENTATION_LEDGER.md`, `docs/Plans/PHASE_2_dashboard-todos.md` §§ 1.4, 2 y 4
- Agentes en vuelo: ninguno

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
