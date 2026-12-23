# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: 5 — Resumen diario (plan `docs/Plans/PHASE_5_resumen-diario.md`, propuesto el 2026-12-23, falta la aprobación) · Última fase cerrada: 4 — Correo (PR #53 y #56 a `master`, 2026-12-22; reporte en `tools/qa-analysis/reports/phase4-2026-12-22.md`; `mail` liberado en production con D-090)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| 1 · Resumen en el backend | pendiente | Coder | `feature/resumen-backend` | — | 2026-12-23 | |
| 2 · Dashboard y e2e | pendiente | Coder | `feature/resumen-dashboard` | — | 2026-12-23 | |
| 3 · Cierre de la fase | pendiente | Orchestrator + Reviewer | — | — | 2026-12-23 | |

Cuota al 2026-12-23 ~00:20: 5 h ~5 % · semanal 17 %.

## Bloqueos y dudas abiertas

- Después de la fase 5 va la limpieza del rezago de correo (D-094). Son 3 857 no leídos, por categoría: Promociones, Social, Actualizaciones y Principal.
- Los 10 correos de prueba de `jarvis-test` están en la bandeja real, así que el triage de production también los procesa. El usuario puede borrarlos cuando ya no se necesiten.
- Observaciones bajas del Reviewer de la fase 4:
  - el simulacro no da el total de no leídos por categoría (`unread_total`);
  - una propuesta de regla solo ofrece remitente, sin la alternativa de dominio o asunto;
  - la propuesta muestra la regla pero no la línea YAML exacta.
- Una primera página llena de dudosos ya vistos puede frenar el triage (`backend/src/jarvis/mail/README.md`).
- Sin probar con el cerebro real:
  - la segunda señal de Promociones;
  - `updates` y `primary` en production;
  - aceptar una propuesta con invitados.
- Mejoras de la fase 3:
  - una herramienta local `dates_read`;
  - una serie recurrente muestra solo su primer evento hasta el siguiente Refresh;
  - la acción parcial `partial` no cuenta como propia;
  - un deshacer exacto terminó una vez sin llamar a la herramienta;
  - una propuesta deshecha no se puede volver a proponer.
- Restos en el sandbox de Notion que el usuario puede borrar a mano (ver el reporte de la fase 3).
