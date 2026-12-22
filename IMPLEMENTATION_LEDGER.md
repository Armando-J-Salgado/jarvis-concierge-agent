# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: ninguna (siguiente: 4 — Correo, plan por escribir) · Última fase cerrada: 3 — Calendario y noticias (PR #43 a `master`, 2026-12-22; reporte en `tools/qa-analysis/reports/phase3-2026-12-22.md`; `calendar` liberado en production con D-074, solo en el calendario principal, tras su smoke real y la corrección de claves del principal)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |

Cuota al 2026-12-22 ~12:20: 5 h ~30 % · semanal 11 %.

## Bloqueos y dudas abiertas

- Mejoras anotadas para más adelante:
  - una herramienta local `dates_read` para que el chat lea la caché de Fechas en vez de `list_events`;
  - crear una serie recurrente muestra solo el primer evento hasta el siguiente Refresh;
  - una acción de lote parcial (`failed`, motivo `partial`) no cuenta como propia para D-072, así que su deshacer quedaría bloqueado (mismo caso que `undo_failed`, sin observar todavía);
  - en el primer smoke de production, un lote exacto de deshacer terminó sin que el modelo llamara a la herramienta. Hay un log de contadores (`exact order did not run all its calls`) para confirmarlo si vuelve a pasar;
  - una propuesta de borrado deshecha no se puede volver a proponer sin deshacer el finalizar (arrastre de la fase 2).
- Sin probar con el cerebro real (cubierto por tests): aceptar una propuesta con invitados (mandaría una invitación) y los rechazos de escritura en el calendario principal o en los festivos desde staging.
- Restos en el sandbox de Notion que el usuario puede borrar a mano: la base "TO-DOs" vieja dentro de "Sandbox Project A", la vista "Overview", "Jarvis Smoke Project" y "Review Smoke" (Finished) con sus TO-DOs, y el TO-DO de inyección del Reviewer. Jarvis no los usa.
