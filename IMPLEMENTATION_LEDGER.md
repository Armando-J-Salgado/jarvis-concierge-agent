# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: 6B — Palabra de activación (plan `docs/Plans/PHASE_6B_palabra-de-activacion.md`, aprobado el 2026-12-28) · Última fase cerrada: 6 — Voz y esfera (PR #71 a `master`, 2026-12-28; reporte en `tools/qa-analysis/reports/phase6-2026-12-23.md`)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| 1 · Prueba inicial con la voz del usuario | terminada | Orchestrator | `feature/palabra-activacion` | #79 | 2026-12-28 | La frase, 20 de 20; encima de la voz de Jarvis, 9 de 10 sin los filtros del navegador (D-126). Los 30 min de ambiente sin filtros pasan al cierre |
| 2 · Escucha en el servidor | terminada | Coder | `feature/escucha-servidor` | #80 | 2026-12-28 | Probado con el servidor real y voz sintética: frase, orden, seguimiento y transcripción correctos. 0.3 % de un núcleo en silencio y 2.2 % con voz |
| 3 · Palabra de activación en el dashboard | terminada | Coder + Orchestrator | `feature/palabra-dashboard` | #81 | 2026-12-28 | Probado en Chromium con la voz real, el cerebro falso y un micrófono simulado: frase, orden, respuesta hablada y segunda orden sin la frase. Cinco defectos corregidos en la revisión |
| 4 · Cierre | en curso | Orchestrator + Reviewer | `feature/cierre-fase-6b` | #82 | 2026-12-28 | Reviewer: no apta, 1 falla bloqueante, 2 mayores y 5 menores (`tools/qa-analysis/reports/phase6b-2026-12-28.md`). Corregidas; la palabra suelta al interrumpir queda por confirmar. En pausa hasta la prueba del usuario (`HANDOFF.md`) |

Cuota al 2026-12-28 21:30: 5 h 17 % · semanal 4 %.

## Bloqueos y dudas abiertas

- Palabra de activación, para el cierre de la fase 6B:
  - falta la prueba del usuario con el Jarvis real (`tools/qa-analysis/SMOKE_MANUAL.md`, Fase 6B), que incluye interrumpir a Jarvis y los 30 min de ambiente sin filtros;
  - la prueba en el navegador `layout.spec.ts` ("opening and closing the bar gives back the same panel sizes") falló una vez por 12.9 px y no se repitió; sin causa conocida;
  - límite menor: un clic en el micrófono justo mientras se conecta la escucha abre un segundo micrófono.
- Límites aceptados de la voz (fase 6):
  - mientras transcribe no se puede cancelar;
  - la respuesta real llega en un solo bloque, así que la voz espera a la respuesta completa.
- Arrastre de un TO-DO que a veces no mueve la tarjeta: 1 caso en unos 237 tras el arreglo, sin causa conocida. Los botones hacen lo mismo. Prioridad baja.
- La fase 7 no empieza sin indicación del usuario.
- Después de la fase 7 va la limpieza del rezago de correo (D-099). Son 3 857 no leídos, por categoría.
- Los 10 correos de prueba de `jarvis-test` están en la bandeja real, así que el triage de production los procesa y puede marcarlos leídos. El usuario puede borrarlos cuando ya no se necesiten.
- Límites aceptados del resumen diario (fase 5):
  - un correo leído directamente en Gmail sigue en "importantes de hoy" hasta 24 h;
  - la plantilla de respaldo puede quedar por debajo de 300 palabras en un día casi vacío;
  - el SDK todavía lista las herramientas en el contexto `summary` (el filtro las rechaza);
  - la cuota "antes" es nula en el primer resumen tras arrancar.
- Observaciones bajas del Reviewer de la fase 4:
  - el simulacro no da `unread_total`;
  - las propuestas de regla solo ofrecen el remitente;
  - la propuesta no muestra la línea YAML exacta.
- Una primera página llena de dudosos ya vistos puede frenar el triage (`backend/src/jarvis/mail/README.md`).
- Sin probar con el cerebro real:
  - ordenar el correo con una orden hablada o escrita (solo pruebas automáticas);
  - la segunda señal de Promociones;
  - `updates` y `primary` en production;
  - aceptar una propuesta con invitados.
- Mejoras de la fase 3:
  - `dates_read`;
  - una serie recurrente muestra solo su primer evento hasta el siguiente Refresh;
  - la acción `partial` no cuenta como propia;
  - un deshacer exacto terminó una vez sin llamar a la herramienta;
  - una propuesta deshecha no se puede volver a proponer.
- Restos en el sandbox de Notion que el usuario puede borrar a mano (reporte de la fase 3).
