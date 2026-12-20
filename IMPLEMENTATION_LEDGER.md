# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: 3 — Calendario y noticias (plan `docs/Plans/PHASE_3_calendario-noticias.md`, aprobado el 2026-12-19) · Última fase cerrada: 2 — Dashboard base y TO-DOs (PR #33 y #36 a `master`, 2026-12-19; reporte en `tools/qa-analysis/reports/phase2-2026-12-19.md`)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| 1 · Capturas reales y configuración | en curso | Orchestrator | — | — | 2026-12-19 | Hecho: `calendar_id` de "Jarvis Test" en `config/staging/sandbox.yaml`; capturados `list_calendars`, `list_events`, `create_event` (con Meet) y `update_event` (§ 1.2–1.3 del plan). Falta: `get_event`, `delete_event`, evento recurrente, `WebSearch` en el SDK y los YAML de config |
| 2 · Calendario en el backend | pendiente | Coder | `feature/calendario-backend` | — | 2026-12-19 | |
| 3 · Noticias en el backend | pendiente | Coder | `feature/noticias-backend` | — | 2026-12-19 | |
| 4 · Paneles de Fechas y Noticias, y e2e | pendiente | Coder | `feature/paneles-fechas-noticias` | — | 2026-12-19 | |
| 5 · Cierre de la fase | pendiente | Orchestrator + Reviewer | — | — | 2026-12-19 | |

Cuota al 2026-12-19 ~20:00: 5 h 56 % · semanal 7 %.

## Bloqueos y dudas abiertas

- Restos en el sandbox de Notion que el usuario puede borrar a mano: la base "TO-DOs" vieja dentro de "Sandbox Project A", la vista "Overview", "Jarvis Smoke Project" y "Review Smoke" (Finished) con sus TO-DOs, y el TO-DO de inyección del Reviewer. Jarvis no los usa.
- Arrastre de la fase 2 (incluido en el plan): normalizar `data_source_id` con guiones (feature 2, paso 8) y respuestas viejas tras una escritura (regla en `SYSTEM.md`, feature 2, paso 7). Pendiente sin feature asignada: una propuesta de borrado deshecha no se puede volver a proponer.
