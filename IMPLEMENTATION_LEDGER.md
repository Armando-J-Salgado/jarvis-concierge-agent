# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: **2 — Dashboard base y TO-DOs** · Plan: [docs/Plans/PHASE_2_dashboard-todos.md](docs/Plans/PHASE_2_dashboard-todos.md)
Inicio: 2026-12-16 · Última actualización: 2026-12-16 · Cuota 5 h / semanal: 25 % / 15 %

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| Plan de la fase 2, sandbox de Notion y decisiones D-053 a D-058 | en curso | Orchestrator | feature/plan-fase-2 | — | 2026-12-16 | Sandbox "Jarvis Sandbox" creado en Notion con Projects, un proyecto y 5 TO-DOs de prueba; formas reales de las respuestas capturadas. Plan en espera de la aprobación del usuario |
| Lectores reales de Notion y `fuentes-notion` v2 | pendiente | Coder | feature/notion-lectores | — | — | — |
| Llamadas exactas en lote y herramientas locales | pendiente | Coder | feature/exact-lote | — | — | — |
| TO-DOs: lectura, caché, cola local y sincronización | pendiente | Coder | feature/todos-backend | — | — | — |
| Proyectos de Notion: crear, finalizar y eliminar con propuesta | pendiente | Coder | feature/proyectos-notion | — | — | — |
| Dashboard base: distribución, barra de órdenes, cuota y acciones | pendiente | Coder | feature/dashboard-base | — | — | — |
| Panel de TO-DOs y pruebas e2e | pendiente | Coder | feature/panel-todos | — | — | — |
| Cierre de la fase: Reviewer, smoke real y PR a master | pendiente | Orchestrator + Reviewer | — | — | — | — |

## Bloqueos y dudas abiertas

- Aprobación del usuario del plan de la fase 2 y de las propuestas D-053 a D-058.
- La forma de la respuesta de un borrado confirmado en Notion queda sin capturar (el control de permisos de la sesión de desarrollo bloqueó el borrado de prueba); se captura en el cierre con Jarvis en staging.
