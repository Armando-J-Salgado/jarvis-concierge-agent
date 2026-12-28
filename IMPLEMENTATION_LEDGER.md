# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: 6 — Voz y esfera (plan `docs/Plans/PHASE_6_voz-y-esfera.md`, aprobado el 2026-12-23) · Última fase cerrada: 5 — Resumen diario (PR #62 a `master`, 2026-12-23; reporte en `tools/qa-analysis/reports/phase5-2026-12-23.md`; cuota medida en D-098)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| 1 · Voz en el backend | terminada | Coder | `feature/voz-backend` | #64 | 2026-12-23 | Whisper `small` con WER 0 en 5/5 frases y 2.57 s de transcripción media; Kokoro tarda ~1 s por frase; carga de modelos en 5–6 s |
| 2 · Esfera 3D | terminada | Coder | `feature/esfera-3d` | #66 | 2026-12-23 | Esfera, selector de colores y rediseño de botones y paneles (D-106), revisados en el navegador |
| 3 · Micrófono y voz en el dashboard | terminada | Coder | `feature/voz-dashboard` | #69 | 2026-12-23 | Tres encargos: la voz (D-107), los paneles Actions y TO-DOs (D-110, D-111), y tipografía, barra oculta y arreglos de la UI (D-108, D-109, D-112) |
| 4 · Cierre de la fase | en revisión | Orchestrator + Reviewer | `feature/cierre-fase-6` | #70, #71 (a `master`, sin mergear) | 2026-12-23 | Reviewer: apta con observaciones, 6 fallas menores corregidas (`tools/qa-analysis/reports/phase6-2026-12-23.md`). Micrófono sin círculo y altura de los paneles listos (D-115, D-116). Falta la prueba del usuario con su voz (`SMOKE_MANUAL.md`, Fase 6) |
| 5 · Observaciones de la prueba de voz | terminada | Coder (2) | `feature/voz-observaciones` | #73 | 2026-12-23 | Voz sin pausas y texto con el primer sonido (D-117), órdenes que esperan los datos frescos (D-118), subtítulo con margen y desvanecido (D-119). Con Claude y voz reales: noticias sin nada guardado, 42 s hasta la voz (20 s de búsqueda); calendario, 8.4 s; TO-DOs con refresh, 30 s; pausa máxima entre trozos, 0.12 s. El usuario lo probó: la voz tardó más de 2 min en sonar (ver D-120) |
| 6 · Voz natural (segunda prueba) | terminada | Coder (2) | `feature/voz-natural` | #74 | 2026-12-23 | Voz y texto frase por frase (D-120), espera con frase, sonido y etiqueta (D-121), tono que interpreta y resumen de 130 a 240 palabras (D-122), servidor de 3.3 a 1.1 GB (D-123). Con Claude y voz reales: primera señal hablada a los 2–4 s; calendario, 19 s; noticias sin nada guardado, 44 s; resumen, 55 s. El resumen ahora recibe las fechas de los TO-DOs (antes las deducía del nombre). El usuario lo probó: más fluida |
| 7 · Sonido de espera | en revisión | Orchestrator | `feature/sonido-carga` | #75 y el PR de esta rama | 2026-12-28 | El de #75 era demasiado lento para el usuario. Eligió tres notas cortas que suben y una pausa (D-124) entre cinco opciones. Falta su OK para mergear #71 a `master` |

Cuota al 2026-12-28 13:26: 5 h 1 % · semanal 0 %.

## Bloqueos y dudas abiertas

- Palabra de activación (después de la fase 6, decidido por el usuario el 2026-12-23): el usuario podría cambiarle el nombre a Jarvis, así que el diseño debe permitir otra frase. Candidatos: openWakeWord (modelo "hey jarvis" listo, solo uso no comercial) o un detector de vocabulario abierto. Interruptor apagado por defecto e indicador visible.
- Límites aceptados de la voz (fase 6):
  - mientras transcribe no se puede cancelar;
  - la respuesta real llega en un solo bloque, así que la voz espera a la respuesta completa.
- Arrastre de un TO-DO que a veces no mueve la tarjeta: 1 caso en unos 237 tras el arreglo, sin causa conocida. Los botones hacen lo mismo. Prioridad baja.
- El usuario pidió terminar la fase y esperar indicaciones: el PR a `master` se abre sin mergear.
- Al cerrar la fase hace falta la prueba del usuario con voz real.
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
