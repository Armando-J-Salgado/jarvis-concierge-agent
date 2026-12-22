# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: 3 — Calendario y noticias (plan `docs/Plans/PHASE_3_calendario-noticias.md`, aprobado el 2026-12-19) · Última fase cerrada: 2 — Dashboard base y TO-DOs (PR #33 y #36 a `master`, 2026-12-19; reporte en `tools/qa-analysis/reports/phase2-2026-12-19.md`)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| 1 · Capturas reales y configuración | terminada | Orchestrator + Coder | `feature/capturas-config` | #38 | 2026-12-22 | Hecho: todas las capturas de Calendar (§ 1.3 del plan: `get_event`, `delete_event`, recurrentes, paginación, calendario vacío sin `events`); "Jarvis Test" quedó vacío; `intereses-noticias.yaml` y `calendario.yaml` en staging y production (los `query` quedan comentados hasta la feature 3); ejemplo `config/examples/calendario.yaml`. `WebSearch` capturado con `tools/spikes/brain/websearch_probe.py` (§ 1.3 bis): resultados estructurados `{title, url}`, D-069 confirmada |
| 2 · Calendario en el backend | en curso | Coder | `feature/calendario-backend` | — | 2026-12-22 | En dos encargos: 2a (lectores, caché y rutas de Fechas, panel al instante, D-072) y 2b (editar con deshacer D-068, D-070, skill `calendario`, regla de `SYSTEM.md`, arrastre de `data_source_id`, integración). En curso: 2a |
| 3 · Noticias en el backend | pendiente | Coder | `feature/noticias-backend` | — | 2026-12-19 | |
| 4 · Paneles de Fechas y Noticias, y e2e | pendiente | Coder | `feature/paneles-fechas-noticias` | — | 2026-12-19 | |
| 5 · Cierre de la fase | pendiente | Orchestrator + Reviewer | — | — | 2026-12-19 | |

Cuota al 2026-12-22 ~09:20: 5 h 0 % · semanal 8 %.

## Bloqueos y dudas abiertas

- Restos en el sandbox de Notion que el usuario puede borrar a mano: la base "TO-DOs" vieja dentro de "Sandbox Project A", la vista "Overview", "Jarvis Smoke Project" y "Review Smoke" (Finished) con sus TO-DOs, y el TO-DO de inyección del Reviewer. Jarvis no los usa.
- Arrastre de la fase 2 (incluido en el plan): normalizar `data_source_id` con guiones (feature 2, paso 8) y respuestas viejas tras una escritura (regla en `SYSTEM.md`, feature 2, paso 7). Pendiente sin feature asignada: una propuesta de borrado deshecha no se puede volver a proponer.
