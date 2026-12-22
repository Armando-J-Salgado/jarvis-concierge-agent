# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: 3 — Calendario y noticias (plan `docs/Plans/PHASE_3_calendario-noticias.md`, aprobado el 2026-12-19) · Última fase cerrada: 2 — Dashboard base y TO-DOs (PR #33 y #36 a `master`, 2026-12-19; reporte en `tools/qa-analysis/reports/phase2-2026-12-19.md`)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| 1 · Capturas reales y configuración | terminada | Orchestrator + Coder | `feature/capturas-config` | #38 | 2026-12-22 | Hecho: todas las capturas de Calendar (§ 1.3 del plan: `get_event`, `delete_event`, recurrentes, paginación, calendario vacío sin `events`); "Jarvis Test" quedó vacío; `intereses-noticias.yaml` y `calendario.yaml` en staging y production (los `query` quedan comentados hasta la feature 3); ejemplo `config/examples/calendario.yaml`. `WebSearch` capturado con `tools/spikes/brain/websearch_probe.py` (§ 1.3 bis): resultados estructurados `{title, url}`, D-069 confirmada |
| 2 · Calendario en el backend | terminada | Coder | `feature/calendario-backend` | #39 | 2026-12-22 | 2a y 2b entregados y verificados (1709 tests y 10 de integración en verde). D-073 (`tzdata`). Formatos del deshacer probados contra el conector real en "Jarvis Test" (desfase, `""` borra y todo el día de ida y vuelta). El skill lee con `list_events`; `dates_read` queda como mejora futura. Cambió `runtime/SYSTEM.md` (regla de responder tras escribir): el usuario lo revisa |
| 3 · Noticias en el backend | terminada | Coder | `feature/noticias-backend` | #40 | 2026-12-22 | Verificado (1791 tests y 13 de integración en verde). Lote con contexto `news` propio (con conectores rechazados), herramientas locales `news_read` y `news_refresh` (capacidad `system`) y skill `noticias`. El Orchestrator activó los `query` en `config/staging` y `config/production` (8 temas, cargan bien) |
| 4 · Paneles de Fechas y Noticias, y e2e | terminada | Coder | `feature/paneles-fechas-noticias` | #41 | 2026-12-22 | Paneles y e2e verificados (vitest 209, e2e `-Phase 3` 10 de 10, incluye la fase 2). Corregido: si el job de un Refresh falla, el panel deja de esperar y muestra "The refresh failed. Try again." (Fechas, Noticias y TO-DOs) |
| 5 · Cierre de la fase | en curso | Orchestrator + Reviewer | `feature/cierre-fase-3` | — | 2026-12-22 | Reviewer: "apto con observaciones" (`tools/qa-analysis/reports/phase3-2026-12-22.md`). Smoke real bien en staging (crear, editar y deshacer; Noticias 8 × 3 titulares) y en production (solo lectura; crear rechazado). Corregidas F-01 (propuesta de eventos con invitados, `event_propose`) y F-02 a F-04. Re-verificado por el Orchestrator (1851 tests, 16 de integración, e2e 10 de 10; smoke real de proponer y rechazar en "Jarvis Test", que quedó vacío): **apto** |

Cuota al 2026-12-22 ~12:05: 5 h 21 % · semanal 10 %.

## Bloqueos y dudas abiertas

- Restos en el sandbox de Notion que el usuario puede borrar a mano: la base "TO-DOs" vieja dentro de "Sandbox Project A", la vista "Overview", "Jarvis Smoke Project" y "Review Smoke" (Finished) con sus TO-DOs, y el TO-DO de inyección del Reviewer. Jarvis no los usa.
- Arrastre de la fase 2 (incluido en el plan): normalizar `data_source_id` con guiones (feature 2, paso 8) y respuestas viejas tras una escritura (regla en `SYSTEM.md`, feature 2, paso 7). Pendiente sin feature asignada: una propuesta de borrado deshecha no se puede volver a proponer.
