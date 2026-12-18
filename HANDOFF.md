# Handoff

> Contexto para retomar el trabajo si se agota la cuota (5 h o semanal), al pausar o al terminar una sesión con trabajo pendiente (D-023).
> Solo lo escribe el Orchestrator. Es un solo archivo y se sobrescribe cada vez. Cuando no hay nada pendiente, contiene únicamente la línea de estado vacío.

## Handoff — 2026-12-18 00:10
- Motivo: sesión larga (preventivo); el trabajo sigue en curso
- Fase y feature en curso: fase 2 · "Proyectos de Notion: crear, finalizar y eliminar con propuesta" (Coder trabajando)
- Rama y último commit: `feature/proyectos-notion` · 8bfb421 docs: start Notion projects feature
- Hecho: features 2 (#26), 3 (#27) y 4 (#28) mergeadas a `development`. D-059 (en exacto se ejecuta el input autorizado) y D-060 (Refresh por vistas guardadas "Jarvis · Open", porque `rows`/`sql` comparten un cupo del workspace) registradas. Vistas "Jarvis · Open" creadas en el sandbox. `config/staging/fuentes-notion.yaml` (local, no versionado) con `open_view_url`.
- A medias: feature 5 en manos del Coder. Al entregar: agregar `projects.todos_property: "TO-DOs"` a `config/staging/fuentes-notion.yaml`, verificar, smoke real (crear proyecto → deshacer; finalizar → aceptar borrado → deshacer = restaurar) y PR.
- Siguiente paso concreto: revisar el reporte del Coder de la feature 5; luego feature 6 (dashboard base, frontend nuevo) y 7 (panel + e2e).
- Decisiones o dudas abiertas: forma del borrado confirmado en Notion (se captura en el smoke de la feature 5). En production hay que crear las vistas "Jarvis · Open" al montar la estructura (cierre).
- Leer primero: `IMPLEMENTATION_LEDGER.md`, `docs/Plans/PHASE_2_dashboard-todos.md` §§ 7–10, `DECISIONS.md` D-059 y D-060
- Agentes en vuelo: Coder de la feature 5 (reporte pendiente)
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
