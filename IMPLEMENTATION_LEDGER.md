# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: **2 — Dashboard base y TO-DOs** · Plan: [docs/Plans/PHASE_2_dashboard-todos.md](docs/Plans/PHASE_2_dashboard-todos.md)
Inicio: 2026-12-16 · Última actualización: 2026-12-18 · Cuota 5 h / semanal: 52 % / 25 %

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| Plan de la fase 2, sandbox de Notion y decisiones D-053 a D-058 | terminada | Orchestrator | feature/plan-fase-2 | #25 | 2026-12-16 | Plan aprobado por el usuario; D-053 a D-058 registradas. Sandbox en Notion: Projects, base global All TO-DOs con 6 TO-DOs de prueba, tablero por proyecto y 9 gráficos de métricas en plegables (Education Plus; el dashboard de widgets exige Business) |
| Lectores reales de Notion y `fuentes-notion` v2 | terminada | Coder | feature/notion-lectores | #26 | 2026-12-17 | Lectores con las formas reales; procedencia por ancestor-path (también fetch de base, que registra base y data source; falla cerrado si el texto trae el bloque repetido); `fuentes-notion` v2. `notion-update-view` queda rechazada por no estar en el catálogo (D-037 sin cambios) |
| Llamadas exactas en lote y herramientas locales | terminada | Coder | feature/exact-lote | #27 | 2026-12-17 | Lote exacto con cupo por llamada; herramientas locales `mcp__jarvis__*`; extractores con las formas reales de entrada; respuestas MCP normalizadas en el ToolGate. Smoke real OK: 4 TO-DOs + 1 proyecto leídos y 9 recursos observados. `config/staging/fuentes-notion.yaml` escrito por el Orchestrator |
| TO-DOs: lectura, caché, cola local y sincronización | terminada | Coder | feature/todos-backend | #28 | 2026-12-17 | Refresh por vistas guardadas "Jarvis · Open" (D-060), cola local con cambios en vuelo, sync en lotes de 5, production sin escrituras. D-059: en exacto se ejecuta el input autorizado. Smoke real en staging OK: Refresh (4 en Hoy), marcar, sincronizar (Start (actual) = hoy en Notion), deshacer (fecha borrada) |
| Proyectos de Notion: crear, finalizar y eliminar con propuesta | en curso | Coder | feature/proyectos-notion | — | 2026-12-18 | Implementada y en verde (1455 tests, rama sin PR). Smoke real en staging OK: crear proyecto por orden (con tablero), crear TO-DO por orden, finalizar (deshacible) + propuesta, aceptar borrado (proyecto + TO-DO a la papelera), deshacer (restaura), deshacer finalizar. D-061: en exacto se carga la herramienta con ToolSearch select. Falta: PR |
| Dashboard base: distribución, barra de órdenes, cuota y acciones | pendiente | Coder | feature/dashboard-base | — | — | — |
| Panel de TO-DOs y pruebas e2e | pendiente | Coder | feature/panel-todos | — | — | — |
| Cierre de la fase: Reviewer, smoke real y PR a master | pendiente | Orchestrator + Reviewer | — | — | — | — |

## Bloqueos y dudas abiertas

- La forma de la respuesta de un borrado confirmado en Notion queda sin capturar (el control de permisos de la sesión de desarrollo bloqueó el borrado de prueba); se captura en el cierre con Jarvis en staging.
- Restos en el sandbox que el usuario puede borrar a mano (el borrado desde la sesión está bloqueado): la base "TO-DOs" vieja dentro de "Sandbox Project A" y la vista dashboard "Overview" al final de "Jarvis Sandbox". Jarvis no los usa.
