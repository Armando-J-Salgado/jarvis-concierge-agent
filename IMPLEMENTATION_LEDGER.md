# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: 5 — Resumen diario (plan `docs/Plans/PHASE_5_resumen-diario.md`, aprobado el 2026-12-23) · Última fase cerrada: 4 — Correo (PR #53 y #56 a `master`, 2026-12-22; reporte en `tools/qa-analysis/reports/phase4-2026-12-22.md`; `mail` liberado en production con D-090)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| 1 · Resumen en el backend | terminada | Coder | `feature/resumen-backend` | #58 | 2026-12-23 | Smoke real en staging: 436 palabras, 5 secciones en orden, sin respaldo, 95 s; la inyección no aparece entre los importantes; sandbox restaurado. La cuota "antes" sale nula en el primer resumen tras arrancar |
| 2 · Dashboard y e2e | terminada | Coder | `feature/resumen-dashboard` | #59 | 2026-12-23 | Botón activo, vista "Summary" con las cinco secciones, enlaces seguros de titulares (la URL no llega al modelo) y lista de informativos; e2e fase 5 17/17, con el spec del resumen en un proyecto aparte |
| 3 · Cierre de la fase | en revisión | Orchestrator + Reviewer | `fix/resumen-informativos` | — | 2026-12-23 | Reviewer: apto con observaciones (reporte `tools/qa-analysis/reports/phase5-2026-12-23.md`). Corregidas sus dos observaciones bajas: la lista de informativos incluye los que Jarvis marcó leídos, y el redactor apunta a unas 380 palabras (había salido 441 y 445). Falta el PR a `master` |

Cuota al 2026-12-23: 5 h ~20 % · semanal 19 %.

## Bloqueos y dudas abiertas

- Resumen (feature 1), límites aceptados por el Orchestrator:
  - un correo leído directamente en Gmail sigue en "importantes de hoy" hasta 24 h;
  - la plantilla de respaldo puede quedar por debajo de 300 palabras en un día casi vacío;
  - el contexto `summary` rechaza las herramientas en el filtro, pero el SDK todavía las lista;
  - la cuota "antes" es nula en el primer resumen tras arrancar.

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
