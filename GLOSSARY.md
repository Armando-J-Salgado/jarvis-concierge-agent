# Glosario

Este archivo es un diccionario de términos del proyecto, con reglas para que agentes y usuario se comuniquen con claridad. Si un término nuevo aparece en más de un documento, se agrega aquí.

## A. Reglas de comunicación

1. **Al reportar avance se nombra la funcionalidad visible**, no un identificador.
   - ✅ "Ya funciona deshacer en la papelera de Gmail."
   - ❌ "La tarea F1 está terminada."
2. **Las decisiones se citan con su ID y su nombre corto:** "según D-012 (estrategia de pruebas)…". Un ID solo no le dice nada a quien lee.
3. **Los estados del ledger se escriben siempre igual:** `pendiente`, `en curso`, `en revisión`, `terminada`.
4. **Ante una falla se dice qué falló, con qué evidencia y qué se propone.** No se usan eufemismos ("casi funciona") ni se declara algo terminado sin haberlo verificado.
5. **Cada término de esta lista se usa siempre con el mismo nombre.** No se inventan sinónimos (por ejemplo, "cerebro" y no "motor", "núcleo IA" o "LLM backend").
6. **Las rutas se citan como `archivo:línea`** cuando apuntan a código.

## B. Diccionario

### Producto

| Término | Significado | No confundir con |
| --- | --- | --- |
| Jarvis | El concierge personal: backend, dashboard y voz | El equipo de agentes que lo desarrolla |
| Dashboard | La página web local (`localhost`) con los paneles, la esfera y la barra de cuota | — |
| Panel | Una de las cuatro zonas de datos: **Acciones**, **TO-DOs**, **Noticias** y **Fechas** | — |
| Esfera | La animación 3D central. Tiene cuatro estados: reposo, escuchando, pensando y hablando | — |
| Barra de cuota | La barra del dashboard con el uso de la ventana de 5 h y de la semanal del plan Pro | La statusline del equipo de desarrollo |
| Barra de órdenes | El campo de texto para dar órdenes sin voz (D-021) | — |
| Subtítulo | El texto bajo la esfera con lo que Jarvis dice | — |
| Orden | Lo que el usuario pide por voz o por texto. Puede cruzar capacidades | — |
| Capacidad | Un área funcional: TO-DOs y Notion, calendario, noticias, correo, resumen diario | Skill (la implementación de una capacidad) |

### Capacidades

| Término | Significado | No confundir con |
| --- | --- | --- |
| Resumen diario | El informe hablado de 2 a 3 minutos que además llena todos los paneles. Se lanza a mano | Refresh |
| Refresh | Vuelve a consultar los TO-DOs y corre el triage del correo nuevo. No actualiza noticias ni fechas | Resumen diario |
| Triage | La clasificación del correo nuevo desde la última pasada | Limpieza inicial |
| Limpieza inicial | El modo aparte para procesar el rezago de no leídos: simulacro → aprobación → ejecución en lotes | Triage |
| Simulacro | Una pasada que clasifica sin tocar nada y muestra lo que haría | — |
| Lote | Un grupo de operaciones que se envía en una sola llamada (correos en la limpieza, cambios de TO-DOs en la sincronización) | — |
| Cola local | El registro en disco de los cambios de estado de TO-DOs pendientes de subir a Notion | Caché |
| Sincronización | La subida en lote de la cola local a Notion | Refresh |
| Caché | Los datos que muestran los paneles mientras no se vuelvan a consultar | Cola local |

### Acciones

| Término | Significado | No confundir con |
| --- | --- | --- |
| Acción ejecutada | Algo que Jarvis ya hizo. Aparece en el panel con **deshacer** | Acción propuesta |
| Acción propuesta | Algo que Jarvis quiere hacer y necesita permiso. Aparece con **aceptar / rechazar** | Acción ejecutada |
| Deshacer | Revertir una acción ejecutada (por ejemplo, restaurar desde la papelera) | — |

### Correo

| Término | Significado |
| --- | --- |
| Importante | Va al resumen con contexto |
| Informativo | Va al resumen solo con asunto y remitente, y se marca como leído |
| Basura | Spam u ofertas fuera de los intereses del usuario. Va a la papelera automáticamente |
| Dudoso | No se toca. Aparece como pregunta en el panel de Acciones |
| Regla de correo | Una entrada de `reglas-correo` (remitente, tema o patrón → grupo) |

### Configuración

| Término | Significado |
| --- | --- |
| `fuentes-notion` | Las bases o páginas de Notion activas: el mapeo de estados a `pending` / `in progress` / `finished` y las 4 propiedades de fecha (D-002) |
| `reglas-correo` | Las reglas de clasificación del correo y los intereses de ofertas |
| `intereses-noticias` | Los temas y sitios preferidos para los titulares |
| `liberaciones` | Las capacidades con escritura permitida en production (D-028) |

Todos estos archivos solo cambian con aprobación del usuario.

### Arquitectura

| Término | Significado | No confundir con |
| --- | --- | --- |
| Cerebro (Brain) | La capa del backend que habla con Claude (Agent SDK o CLI) | El modelo en sí |
| FakeBrain | La implementación del cerebro con respuestas grabadas, para pruebas gratis y repetibles | — |
| Conector | La integración de claude.ai (Gmail, Google Calendar, Notion) que el cerebro usa como herramienta MCP | Skill |
| Filtro de herramientas | El código que decide si el cerebro puede usar una herramienta en un contexto dado | Las instrucciones del prompt |
| Prohibición global | Lo que el filtro bloquea siempre: enviar, reenviar o responder correo, crear borradores y borrar de forma definitiva | Restricción de perfil |
| Perfil de contexto | El conjunto de herramientas permitidas para una pasada (por ejemplo, noticias en solo lectura) | Perfil de datos |
| Skill de runtime | Un skill que usa Jarvis en ejecución (`correo`, `todos`…). Vive en `backend/runtime/plugin/skills/` y se carga como plugin local (D-030) | Skill del equipo |
| Skill del equipo | Un skill del equipo de desarrollo (`orchestrator`, `coder`…). Vive en `.claude/skills/` | Skill de runtime |

### Ambientes

| Término | Significado | No confundir con |
| --- | --- | --- |
| Perfil de datos | `staging` o `production`, según la variable `JARVIS_ENV` (D-027) | Rama de Git |
| Sandbox | Los recursos de prueba dentro de las cuentas reales: la página "Jarvis Sandbox" en Notion, el calendario "Jarvis Test" y la etiqueta `jarvis-test` en Gmail | — |
| Liberación | El permiso del usuario para que una capacidad escriba en production (D-028) | Merge a `master` |
| Rama de integración | `development`: hace de staging del código | Perfil `staging` |
| Rama estable | `master`: la versión que el usuario usa a diario | Perfil `production` |

### Equipo y proceso

| Término | Significado | No confundir con |
| --- | --- | --- |
| Orchestrator | La sesión principal (Opus). Piensa, diseña, planifica, hace grilling y lanza agentes | — |
| Coder | El subagente (Haiku) que implementa un paso del plan con TDD | — |
| Context manager | El subagente (Haiku) que busca y resume contexto. Hace limpieza de docs solo cuando el usuario la pide | — |
| Reviewer | El subagente (Sonnet) que prueba una fase antes del merge a `master`. Diagnostica, no corrige | El CI |
| Fase | Un bloque del plan general que deja algo usable (por ejemplo, "fase 2: dashboard y TO-DOs") | Feature |
| Feature | Una unidad de trabajo dentro de una fase, con su propia rama `feature/*` y su fila en el ledger | Capacidad |
| Ledger | `IMPLEMENTATION_LEDGER.md`: el avance en vivo de la fase activa | Handoff |
| Handoff | `HANDOFF.md`: el contexto para retomar el trabajo tras una pausa o un corte de cuota | Ledger |
| Grilling | Las rondas de preguntas con opciones y una recomendación para afinar un plan | — |
| Spike | Una prueba técnica desechable para resolver una incógnita antes de construir | Prueba automática |
| Smoke | Una prueba rápida con conectores reales, automática o manual (`tools/qa-analysis/SMOKE_MANUAL.md`) | Prueba e2e con FakeBrain |
| Security gate | La etapa del CI que bloquea vulnerabilidades CRITICAL/HIGH y secretos (D-008) | — |
| Cuota | El uso del plan Pro: la ventana de 5 h y la semanal. Umbrales en D-010 | — |
