# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: 4 — Correo (plan `docs/Plans/PHASE_4_correo.md`, aprobado el 2026-12-22) · Última fase cerrada: 3 — Calendario y noticias (PR #43 y #46 a `master`, 2026-12-22; reporte en `tools/qa-analysis/reports/phase3-2026-12-22.md`; `calendar` liberado en production con D-074, solo en el principal)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| 1 · Sandbox de correo y capturas reales | terminada | Usuario + Orchestrator | `feature/correo-capturas` | #48 | 2026-12-22 | Capturas en el plan § 1.3 y D-085; reglas de staging y production creadas. Pendiente menor: reenviar "Una consulta rápida" (el dudoso) |
| 2 · Triage en el backend | terminada | Coder | `feature/correo-triage` | #49 | 2026-12-22 | Pasos 2a y 2b entregados; D-086. Smoke real en staging (10 correos de `jarvis-test`): leídos 2, papelera 1 por regla, etiqueta `jarvis-test/ESEN` 1, dudosos 2 (incluida la inyección), importantes 5; 9 llamadas, todas autorizadas, cero envíos; deshacer las 4 acciones dejó el sandbox igual (la papelera volvió a INBOX) |
| 3 · Dudosos y reglas | terminada | Coder | `feature/correo-dudosos` | #50 | 2026-12-22 | D-087. Smoke real en staging: 2 preguntas; "Junk" mandó a la papelera y propuso la regla por dirección exacta (dominio genérico); aceptar insertó la regla sin tocar el resto del YAML y deshacer lo dejó idéntico byte a byte; las 5 acciones deshechas. Corregido `messageFormat` en `get_message` |
| 4 · Limpieza inicial y e2e | terminada | Coder | `feature/correo-limpieza` | #51 | 2026-12-22 | Por categoría (D-088), Promociones y Social sin modelo (D-089); vista "Inbox cleanup"; cuota publicada desde los lotes exactos; e2e fase 4 14/14. Smoke real en staging (Principal): simulacro 1 papelera, 2 leídos, 1 etiqueta, 6 sin tocar; excluido 1, ejecutado 1 lote de 3 y deshecho; sandbox intacto |
| 5 · Cierre de la fase | en revisión | Orchestrator + Reviewer | `feature/cierre-fase-4` | — | 2026-12-22 | Reviewer: apto con observaciones (`tools/qa-analysis/reports/phase4-2026-12-22.md`); sandbox verificado por el Orchestrator con el conector. Falta el OK del usuario para el PR a `master` y la decisión sobre liberar `mail` |

Cuota al 2026-12-22 ~18:00: 5 h ~23 % · semanal 15 %.

## Bloqueos y dudas abiertas

- Observaciones bajas del Reviewer de la fase 4:
  - `GET /mail/cleanup` no da el total de no leídos de Gmail por categoría (`unread_total`), así que la coherencia del simulacro se contrasta a mano;
  - una propuesta de regla solo ofrece remitente, sin la alternativa de dominio o asunto;
  - la propuesta muestra la regla pero no la línea YAML exacta.
- La primera página llena de dudosos ya vistos puede frenar el triage (documentado en `backend/src/jarvis/mail/README.md`).
- Sin probar con el cerebro real: la segunda señal de Promociones (el sandbox es todo Principal), y `updates` y `primary` en production.

- Mejoras anotadas de la fase 3:
  - una herramienta local `dates_read` para que el chat lea la caché de Fechas;
  - crear una serie recurrente muestra solo el primer evento hasta el siguiente Refresh;
  - una acción de lote parcial (`failed`, motivo `partial`) no cuenta como propia para D-072;
  - un lote exacto de deshacer terminó una vez sin que el modelo llamara a la herramienta (hay un log de contadores para confirmarlo);
  - una propuesta de borrado deshecha no se puede volver a proponer (arrastre de la fase 2).
- Sin probar con el cerebro real (cubierto por tests): aceptar una propuesta con invitados y los rechazos de escritura en el calendario principal o en los festivos desde staging.
- Restos en el sandbox de Notion que el usuario puede borrar a mano: la base "TO-DOs" vieja dentro de "Sandbox Project A", la vista "Overview", "Jarvis Smoke Project" y "Review Smoke" (Finished) con sus TO-DOs, y el TO-DO de inyección del Reviewer.
