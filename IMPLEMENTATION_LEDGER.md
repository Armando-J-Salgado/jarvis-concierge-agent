# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: 4 — Correo (plan `docs/Plans/PHASE_4_correo.md`, aprobado el 2026-12-22) · Última fase cerrada: 3 — Calendario y noticias (PR #43 y #46 a `master`, 2026-12-22; reporte en `tools/qa-analysis/reports/phase3-2026-12-22.md`; `calendar` liberado en production con D-074, solo en el principal)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| 1 · Sandbox de correo y capturas reales | en curso | Usuario + Orchestrator | — | — | 2026-12-22 | El Orchestrator entrega los textos de los correos de prueba y el filtro; el usuario crea `jarvis-test`, `jarvis-test/ESEN` y el filtro, y envía los correos. Después, las capturas con el conector de Gmail (autorizadas para `jarvis-test`) |
| 2 · Triage en el backend | pendiente | Coder | `feature/correo-triage` | — | 2026-12-22 | |
| 3 · Dudosos y reglas | pendiente | Coder | `feature/correo-dudosos` | — | 2026-12-22 | |
| 4 · Limpieza inicial y e2e | pendiente | Coder | `feature/correo-limpieza` | — | 2026-12-22 | |
| 5 · Cierre de la fase | pendiente | Orchestrator + Reviewer | — | — | 2026-12-22 | |

Cuota al 2026-12-22 ~12:45: 5 h ~35 % · semanal 12 %.

## Bloqueos y dudas abiertas

- Mejoras anotadas de la fase 3:
  - una herramienta local `dates_read` para que el chat lea la caché de Fechas;
  - crear una serie recurrente muestra solo el primer evento hasta el siguiente Refresh;
  - una acción de lote parcial (`failed`, motivo `partial`) no cuenta como propia para D-072;
  - un lote exacto de deshacer terminó una vez sin que el modelo llamara a la herramienta (hay un log de contadores para confirmarlo);
  - una propuesta de borrado deshecha no se puede volver a proponer (arrastre de la fase 2).
- Sin probar con el cerebro real (cubierto por tests): aceptar una propuesta con invitados y los rechazos de escritura en el calendario principal o en los festivos desde staging.
- Restos en el sandbox de Notion que el usuario puede borrar a mano: la base "TO-DOs" vieja dentro de "Sandbox Project A", la vista "Overview", "Jarvis Smoke Project" y "Review Smoke" (Finished) con sus TO-DOs, y el TO-DO de inyección del Reviewer.
