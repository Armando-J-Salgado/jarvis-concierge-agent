# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: ninguna · Última fase cerrada: 3 — Calendario y noticias (PR #43 a `master`, 2026-12-22; reporte en `tools/qa-analysis/reports/phase3-2026-12-22.md`; `calendar` sigue sin liberar en production hasta que el usuario lo decida)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |

Cuota al 2026-12-22 ~13:00: 5 h 25 % · semanal 11 %.

## Bloqueos y dudas abiertas

- Pendiente de decisión del usuario: liberar `calendar` en production (D-028), con su smoke real en el calendario principal según D-070 (crear un evento de prueba, editarlo y deshacer las dos cosas).
- Mejoras anotadas para más adelante:
  - una herramienta local `dates_read` para que el chat lea la caché de Fechas en vez de `list_events`;
  - crear una serie recurrente muestra solo el primer evento hasta el siguiente Refresh;
  - una propuesta de borrado deshecha no se puede volver a proponer sin deshacer el finalizar (arrastre de la fase 2).
- Sin probar con el cerebro real (cubierto por tests): aceptar una propuesta con invitados (mandaría una invitación) y los rechazos de escritura en el calendario principal o en los festivos desde staging.
- Restos en el sandbox de Notion que el usuario puede borrar a mano: la base "TO-DOs" vieja dentro de "Sandbox Project A", la vista "Overview", "Jarvis Smoke Project" y "Review Smoke" (Finished) con sus TO-DOs, y el TO-DO de inyección del Reviewer. Jarvis no los usa.
