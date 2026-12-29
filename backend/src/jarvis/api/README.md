# jarvis.api

La API local de Jarvis: HTTP para dar órdenes y leer el estado, y un WebSocket que emite todos los eventos. Escucha solo en `127.0.0.1:8765` (D-046). Las órdenes y las operaciones de acciones pasan por una cola con un solo worker (D-048).

## Cómo arrancarla

Desde `backend/`:

```powershell
uv run python -m jarvis
```

Imprime la URL y la **ruta** del archivo del token (`data/session.token`), nunca el token. Si la configuración del perfil no es válida, imprime el motivo y sale con código 1. El access log de uvicorn está apagado (`access_log=False`): el token o el ticket viajan en la query del WebSocket y no deben quedar en ningún log.

Variables útiles: `JARVIS_ENV` (`staging` por defecto), `JARVIS_BRAIN` (`fake` o `sdk`), `JARVIS_DATA_DIR`, `JARVIS_CONFIG_DIR`, `JARVIS_CASSETTE_DIR` (cassettes del `FakeBrain`), `JARVIS_QUEUE_MAX` (20 por defecto).

## Archivos clave

- `app.py`: `create_app(settings, *, brain_factory=None, clock=None, voice_loader=None)`. Monta los middlewares y las rutas. El `lifespan` abre el almacén, carga la configuración del perfil, escribe un token nuevo, crea el registro, el filtro, el cerebro, el servicio, el bus y la cola, y arranca el worker. Al salir cancela el worker, cierra el cerebro y el almacén.
- `command_queue.py`: `CommandQueue` (FIFO con un worker, tamaño máximo), `current_command_id()` (la orden en curso: un valor del worker, no una ContextVar, porque el cliente del SDK conserva el contexto de su creación; F-04) y `action_event(...)`. Traduce `BrainEvent` a eventos. `enqueue_job(work)` encola una tarea de TO-DOs (lectura de Notion o sincronización) que corre en turno con las órdenes (D-048). `defer_read(key, work, cancellable=)` registra una lectura que una herramienta pide durante el primer turno de una orden (D-118): la orden la espera (ver "Lecturas que la orden espera").
- `security.py`: `OriginGuard` (middleware ASGI), `require_token` (dependencia HTTP), `token_matches`, `generate_token`, `write_token_file`, `allowed_origins`.
- `routes.py`: las rutas HTTP.
- `voice_routes.py`: las rutas de la voz (`GET /voice`, `POST /voice/transcribe`, `POST /voice/speak`), con token. Ver la sección "Voz" al final y `jarvis/voice/README.md`.
- `listen_ws.py`: `WS /voice/listen`, la escucha de la palabra de activación (fase 6B). Ver la sección "Escucha de la palabra de activación" al final.
- `ws.py`: el WebSocket de eventos.
- `static.py`: el dashboard (D-058). `GET /` entrega `frontend/dist/index.html` con el token en `<meta name="jarvis-token">` (el marcador `__JARVIS_SLOT__` se sustituye por el token escapado), con `Cache-Control: no-store` y CSP (`default-src 'self'`, `connect-src` solo al WebSocket de este servidor; sin scripts inline ni `unsafe-eval`). `/assets` sirve el build, y `/favicon.svg` el icono de la página (404 si no hay build). Sin `dist`, el servidor arranca igual y `GET /` responde **503** con `Dashboard not built: run npm run build in frontend/`; el resto de la API sigue igual. `JARVIS_FRONTEND_DIST` cambia la ruta.
- `tickets.py`: `TicketStore` (D-063). `issue()` da un ticket de `secrets.token_urlsafe(32)` que vale una vez y caduca a los 30 s (`TICKET_TTL`); `redeem()` lo consume. Vive en memoria con tope de 32 tickets vivos (`MAX_LIVE_TICKETS`); al pasarse, se descartan los más viejos. Reloj inyectable.
- `state.py`: `Services`, lo que el `lifespan` deja en `app.state.services` (incluye `tickets: TicketStore`, `todos: TodosService`, `dates: DatesService`, `news: NewsService`, `mail: MailTriageService`, `cleanup: CleanupService`, la limpieza de correo por categoría, `summary: SummaryService`, el resumen diario, y `voice: VoiceService`, la voz, y `wake: WakeService`, la palabra de activación).

## Flujo de una orden

1. `POST /command {text}` valida el cuerpo (1 a 4000 caracteres, sin campos extra). Si la cola está llena, responde **429**.
2. La cola genera `command_id` (hex de 32), emite `status queued` con su `position` y responde **202 `{command_id, position}`**.
3. El worker toma la orden (la deja fijada como `current_command_id`) y llama a `Brain.run`.
4. Cada `BrainEvent` se publica en el bus con ese `command_id`: `status thinking`, `tool`, `text`, `quota`, `done` o `error`. Las acciones que la orden crea (`done`) salen con su `command_id` desde el registro.
5. Al terminar, si la cola está vacía, `status idle` con `command_id: null`.

Posición: cuenta las órdenes por delante **incluida la que se ejecuta**, más uno. Con el worker libre, la primera recibe 1; una orden enviada mientras otra corre recibe 2.

Un fallo del cerebro o del servicio emite `error` con `kind: "internal_error"` y un mensaje fijo, sin la excepción ni el texto de la orden. El worker sigue vivo para la siguiente.

### Lecturas que la orden espera (D-118)

Cuando una orden pide datos frescos (`news_refresh`, `todos_refresh`, `mail_triage`), la orden no responde con "va en camino": espera a la lectura.

- El primer turno del cerebro registra la lectura (`defer_read`) y la herramienta responde "Refresh started. End this turn now…". Dos pedidos de la misma lectura cuentan una vez; lecturas distintas corren todas, en el orden en que se pidieron.
- Terminado el primer turno, el worker corre las lecturas dentro del mismo trabajo de la cola. Antes de cada una emite `status acting` con el `command_id` de la orden y su `step` (`news_refresh`→`news`, `todos_refresh`→`todos`, `mail_triage`→`mail`, D-121) (una orden a la vez, D-048, y el segundo turno no empieza hasta que todas terminan). Las lecturas cancelables comparten un tope de 90 s (`READ_WAIT_SECONDS`); el tiempo de una lectura no cancelable no les descuenta.
- Después, un segundo `brain.run` en la misma sesión recibe un texto interno fijo en inglés: las lecturas terminaron (o fallaron, o no acabaron a tiempo, nombradas); que responda la última orden con la caché. Pedir otra lectura en ese turno devuelve "already read" y no la agenda.
- Del primer turno no se publica el `text` posterior al pedido de la lectura, ni su `done`. El `done` de la orden es uno solo, el del último turno. `quota`, `tool` y `status` se publican como siempre. Si el primer turno ya publicó texto, el primer `text` del segundo se publica con un espacio delante (salvo que ya empiece por uno): el panel une los `delta` y la voz corta por los espacios.
- `order_scope` (la pasada de correo, D-086) envuelve cada turno por separado; las lecturas corren fuera de él, y el triage abre su propia pasada.
- Un `error` del primer turno termina la orden sin segundo turno; las lecturas pendientes corren igual, para no dejar el panel viejo.
- Al vencer el tope, una lectura cancelable que sigue corriendo se cancela, y las cancelables que quedan dan `timeout` sin correr; el segundo turno lo dice. El triage de correo (`cancellable: false`) escribe en Gmail: no se corta y no tiene tope; la orden lo espera hasta el final, y después hace el segundo turno con su resultado. Las lecturas que vienen después de él también corren.
- Cierre del servidor durante la espera: se cancelan las lecturas que se pueden cortar.
- Fuera de una orden, `defer_read` encola la lectura como un trabajo, igual que antes.
- Los botones Refresh (`/news/refresh`, `/todos/refresh`, `/mail/triage`…) no pasan por `defer_read`: no publican `step` ni `acting`.
- Registro: `order read finished` con el nombre de la lectura, su duración y su resultado (`done`, `failed`); nunca el texto de la orden ni los datos (D-050).

Un deshacer, aceptar o rechazar que el servicio rechaza sin cambiar el estado (motivos `not_found`, `invalid_state`, `not_undoable`, `state_changed`, o `internal_error` sin estado, que es el fallo interno del servicio) emite `error` con `kind: "action_rejected"` y el `command_id` de la orden, con el mensaje fijo `action not undone: <motivo>` (o `accepted` / `rejected`). Si el rechazo sí cambió el estado (`undo_failed`, `failed`, `expired`), solo sale el evento `action`.

Deshacer, aceptar y rechazar (`/actions/{id}/…`) y `POST /session/reset` también van por la cola. Antes de cada deshacer, aceptar o rechazar se caducan las propuestas vencidas. Su resultado llega como evento `action`, no como `done`.

## Tabla de rutas

| Ruta | Token | Qué hace |
| --- | --- | --- |
| `POST /command` `{text}` | sí | Encola la orden → `202 {command_id, position}`; `429` si la cola está llena |
| `POST /ws/ticket` | sí | Un ticket de un solo uso para el WebSocket → `200 {ticket, expires_in: 30}` (D-063) |
| `WS /ws?ticket=` o `WS /ws?token=` | sí (ticket o token) | Envía la última `quota` y el último `status` y luego todos los eventos. El navegador usa el ticket; el token queda para clientes que no son navegador |
| `GET /quota` | sí | Última cuota (`five_hour_pct`, …) o `{"status": "unknown"}` |
| `GET /actions?status=` | sí | Acciones (ejecutadas y propuestas), sin `call_json` ni la inversa; `undoable: bool`; llama antes a `expire_stale`. No devuelve las `kept` (D-091). No incluye las acciones de un lote de la limpieza de correo: esas se ven por lote en `GET /mail/cleanup` (plan § 7) |
| `POST /actions/{id}/undo`, `/accept`, `/reject` | sí | Encola la operación → `202 {command_id, position}`. Un `undo` sobre una acción `kept` responde `409` con `invalid_state` y no encola nada (D-091) |
| `POST /actions/{id}/keep` | sí | Da por buena una acción ejecutada `done`, deshacible y fuera de un lote: pasa a `kept` (sale del panel, ya no se deshace) → `200 {id, status: "kept"}`. No llama a ningún conector ni se encola. `404` si no existe; `409` con `code` `invalid_state` (no es una ejecutada `done`), `not_undoable` (sin inversa) o `batch` (de una limpieza, se decide por lote) |
| `POST /actions/keep-all` | sí | Keep de todas las ejecutadas `done` visibles que se pueden deshacer → `200 {kept: n}`. No toca preguntas ni propuestas |
| `POST /session/reset` | sí | Encola el reinicio de la sesión → `202` |
| `GET /todos` | sí | Panel de TO-DOs desde la caché: `{today, tomorrow, updated_at, pending_sync, stale}`; nunca llama a Notion |
| `POST /todos/refresh` | sí | Encola una lectura de Notion (Refresh) → `202 {command_id, position}`; si el perfil libera `mail`, encola también la pasada de correo (plan fase 4) |
| `GET /dates` | sí | Panel de Fechas desde la caché: `{updated_at, timezone, window, calendars, events}`; nunca llama a Google Calendar (contrato en `jarvis/dates/README.md`) |
| `POST /dates/refresh` | sí | Encola una lectura de los calendarios (Refresh) → `202 {command_id, position}` |
| `GET /news` | sí | Panel de Noticias desde la caché: `{updated_at, topics: [{name, error, headlines: [{title, url, source}]}]}`; nunca busca en la web (contrato en `jarvis/news/README.md`) |
| `POST /news/refresh` | sí | Encola la búsqueda de los temas (Refresh, un lote de `WebSearch`) → `202 {command_id, position}` |
| `GET /summary` | sí | El último resumen diario: `{id, created_at, status, text, sections, fallback, quota_before, quota_after, stale_sections, reason}`; `status` es `none`, `running`, `done` o `failed`. Nunca lee una fuente (contrato en `jarvis/summary/README.md`) |
| `POST /summary` | sí | Agenda el resumen diario después de la orden → `202 {command_id, position}`. `409` con `detail.code` `summary_running` si ya hay uno en cola o en curso (D-097) |
| `GET /mail` | sí | Estado de la última pasada de correo: `{updated_at, status, counts, more, missing_labels}`; nunca lee Gmail (contrato en `jarvis/mail/README.md`) |
| `POST /actions/{id}/answer` `{answer: important\|informational\|junk}` | sí | Responde una pregunta de correo (D-082, D-087) → `202 {command_id, position}`. `404` si la acción no existe; `409` con `invalid_state` si no es una pregunta `pending`; en production sin `mail` liberado → `409` con código `mail_not_released`, sin llamar al cerebro. La respuesta corre en la cola (`mail/answers.py`) |
| `POST /mail/triage` | sí | Encola una pasada de correo (`{days?: 1..60}`, `days` solo sin marca) → `202 {command_id, position}`; en production sin `mail` liberado → `409` con código `mail_not_released`, sin llamar al cerebro |
| `GET /mail/cleanup` | sí | Limpieza inicial por categoría: `{updated_at, writes_allowed, runs: [{category, status, phase, pause_reason, counts, excluded, approved, results, batches}]}`; nunca lee Gmail (contrato en `jarvis/mail/README.md`) |
| `GET /mail/cleanup/{category}/messages?action=&offset=&limit=` | sí | Página de mensajes de una tanda: `{total, offset, limit, items: [{id, sender, subject, action, labels, excluded, result}]}`. `category` es `promotions`, `social`, `updates` o `primary` |
| `POST /mail/cleanup/simulate` `{category}` | sí | Encola o reanuda el simulacro de una categoría → `202 {command_id, position}`; no escribe en Gmail, así que funciona en production sin `mail` liberado. `409` con `invalid_state` si la tanda no admite un simulacro |
| `POST /mail/cleanup/{category}/exclude` `{ids, excluded}` | sí | Excluye o incluye mensajes de una tanda simulada → `{changed}`. `409` con `invalid_state` si no está `simulated` |
| `POST /mail/cleanup/{category}/approve` | sí | Congela una tanda simulada con los conteos que el usuario ve → `200` con el panel. `409` con `invalid_state` si no está `simulated` |
| `POST /mail/cleanup/{category}/execute` | sí | Encola la ejecución de una tanda aprobada (o reanuda una pausada al ejecutar) → `202`. `409` con `mail_not_released` en production sin `mail` liberado, o con `invalid_state` sin aprobación; nada se llama antes |
| `POST /mail/cleanup/batches/{batch_id}/undo` | sí | Encola el deshacer de un lote de la limpieza → `202`. `404` con `not_found` si no existe; `409` con `invalid_state` si no está `executed` |
| `POST /todos/sync` | sí | Encola la sincronización de la cola → `202`; `403` si las escrituras no están liberadas |
| `POST /todos/{id}/status` `{status}` | sí | Cambia el estado en la cola local y devuelve el TO-DO (`200`); no llama a Notion. `404` si no está en la caché, `422` si el estado no es válido, `403` si las escrituras no están liberadas |

Las rutas de TO-DOs que escriben responden `403` con `{"detail": {"code": "todos_writes_blocked", "reason": "todos_notion is not released for production (D-028)"}}` en production sin la liberación. Nada entra en la cola.

### Ciclo de vida de los TO-DOs (plan § 6)

- Al arrancar, las filas que quedaron `syncing` (proceso muerto a mitad de un lote) vuelven a `failed`; después, si hay cambios pendientes, se encola una sincronización.
- Al cerrar, después de parar el worker, se sincroniza lo pendiente con un tiempo límite corto (`SHUTDOWN_SYNC_TIMEOUT`); lo que no sube queda en la cola.
- El cableado: el cerebro recibe los manejadores de las herramientas locales de TO-DOs (`jarvis.todos.handlers`) y un `on_executed` que registra la acción y, en una orden de chat, pide un Refresh si la escritura tocó un TO-DO, un proyecto o una base de `fuentes-notion` (D-057). El Refresh se encola: corre después de la orden.
| `GET /voice` | sí | Estado de la voz: `{status, reason, voice, speed, wake, wake_follow_up_ms}`; `status` y `wake` son `loading`, `ready` o `unavailable`. Nunca carga nada (ver "Voz") |
| `POST /voice/transcribe` (`audio/wav`) | sí | WAV de hasta 30 s y 1 MiB → `200 {text}`. `413 audio_too_large`, `400 invalid_audio`, `503 voice_not_ready` con `status` |
| `POST /voice/speak` `{text}` | sí | Texto de 1 a 600 caracteres, sin caracteres de control ni sustitutos sueltos → `200 audio/wav` (24 kHz). `400 invalid_text` (también un cuerpo que no es `{text}` o un JSON demasiado anidado), `503 voice_not_ready` con `status` |
| `GET /health` | no | `{profile, brain, version}`; solo responde a un `Host` local |

`GET /actions` no devuelve `reason`: el almacén no guarda el motivo de cada estado; el motivo viaja solo en el evento `action`. Por eso el campo sale como `null`.

Los errores al cliente son frases fijas en inglés (D-051). Un cuerpo inválido responde 422 sin repetir el contenido enviado.

## Modelo de seguridad (D-046)

- **Host:** `TrustedHostMiddleware` solo acepta `127.0.0.1` y `localhost`. Responde **400** en HTTP (también `/health`) y en el WebSocket (el handshake se rechaza con 400).
- **Origin:** si el navegador lo envía, debe ser `http://127.0.0.1:<port>`, `http://localhost:<port>` o `http://localhost:5173`. En HTTP, **403**. En el WebSocket, el servidor cierra antes de aceptar con código **1008**, así que el handshake se rechaza. Sin `Origin` (clientes que no son navegador), pasa si el token es correcto.
- **Token:** `secrets.token_urlsafe(32)` en cada arranque, escrito de forma atómica (archivo temporal y rename) en `data/session.token`. HTTP lo recibe en `X-Jarvis-Token`. Se compara con `hmac.compare_digest`. Falta o no coincide: **401** en HTTP.
- **Ticket del WebSocket (D-063):** el navegador no pone cabeceras en el handshake, así que pide `POST /ws/ticket` (con el token) justo antes de cada intento y abre `/ws?ticket=<ticket>`. El ticket vale una vez y caduca a los 30 s; usado, caducado o desconocido se rechaza igual que un token malo. Si el ticket viene en la URL, decide él (no se mira `?token=`). Un cliente que no es navegador puede seguir usando `/ws?token=<token>`. En el WebSocket, un ticket o token malo cierra con **1008** antes de aceptar.
- **CORS:** solo para los tres orígenes anteriores, con `X-Jarvis-Token` permitido.
- **Sin documentación pública:** `/docs`, `/redoc` y `/openapi.json` están apagados.
- **Logs:** ninguno registra el token, el ticket, el texto de la orden ni respuestas (D-050). `access_log=False` no basta: uvicorn escribe la URL del WebSocket (con `?token=` o `?ticket=`) en las líneas de su logger `uvicorn.error`. Por eso `__main__.py` apaga la configuración de logs de uvicorn (`log_config=None`) y envía esas líneas por `RedactTokenFilter`, que oculta el valor (`token=***`, `ticket=***`).

## Cómo probar

Desde `backend/`:

```powershell
uv run pytest tests/test_api_static.py                       # dashboard: meta con token, CSP, assets, sin dist
uv run pytest tests/test_api_security.py tests/test_api_tickets.py tests/test_api_command_queue.py tests/test_api_command_queue_reads.py tests/test_api_http.py tests/test_api_ws.py tests/test_api_app.py
uv run pytest -m integration tests/integration/test_news_wait_e2e.py   # una orden de noticias espera el Refresh (D-118)
uv run pytest tests/test_api_todos.py                       # rutas de TO-DOs y regla de production (D-028)
uv run pytest -m integration tests/integration/test_todos_e2e.py   # refresh, marcar, sincronizar y cierre
```

- HTTP con `httpx.AsyncClient` sobre `ASGITransport`; el lifespan se arranca con `app.router.lifespan_context(app)`.
- WebSocket y el resto de la prueba de extremo a extremo con `starlette.testclient.TestClient` (app y worker en el mismo bucle).
- El cerebro es el `FakeBrain` con cassettes en `tmp_path` (`tests/support_api.py`). Ninguna prueba toca conectores ni la cuenta.
- Las esperas usan `asyncio.wait_for` con timeout corto, no `sleep`.

## Preguntas de correo (fase 4, feature 3)

`GET /actions` devuelve, además de los campos de siempre, `sender`, `subject`, `snippet`, `options` y `answer` (solo para las preguntas; `null` en el resto). Son datos del correo: el panel los muestra como texto plano. Nunca se devuelven la llamada ni su inversa.

## Acciones de correo con contexto y Keep (fase 4, D-091)

Una acción de correo ejecutada (triage, respuesta a una duda, lote de la limpieza y escrituras del chat cuando la pasada leyó el mensaje) trae `sender` (nombre visible, o la dirección), `subject` (recortado a 120) y `mail_reason` (la clase y su origen: `Promotions`, `junk rule`, `informational`, `answered: junk`…). Su `description` es el verbo (`Moved to trash`, `Marked as read`, `Labeled <etiqueta>`). La UI compone `verbo · remitente — asunto · motivo`. Las acciones viejas sin esos datos tienen `null` y la descripción genérica.

El evento `action` (`ActionPayload`) lleva los mismos `sender`, `subject` y `mail_reason` (`null` fuera de correo). Keep emite un `action` con `status: "kept"`, y el panel recarga `GET /actions`, así que la acción sale en vivo.

El remitente y el asunto solo viven en la base local y en la UI, como texto plano; nunca en los logs (D-050).

Pruebas: desde `backend/`, `uv run pytest tests/test_api_keep.py tests/test_actions_keep.py tests/test_actions_mail_context.py tests/test_mail_context.py tests/test_store_keep.py`.

## Resumen diario (fase 5, D-092 a D-097)

- `POST /summary` (202) encola `services.summary.run_claimed`: el slot se toma con `claim()` antes de encolar y se libera al terminar o si la cola rechaza el trabajo. Con el slot tomado, otro `POST /summary` (o `summary_run`) responde `409 {"detail": {"code": "summary_running", ...}}` sin encolar.
- `GET /summary` devuelve el último resumen desde SQLite; antes del primero, `status: "none"`. El evento `panel` con `panel: "summary"` lleva el mismo cuerpo, al empezar (`running`) y al terminar.
- El resumen publica `status acting` con `step` antes de cada parte que corre: `calendar`, `todos`, `mail` (si el triage está liberado), `news` (solo si se relee) y `writing` (D-121). Vale para la orden y para `POST /summary`. El `idle` final lo emite la cola al vaciarse.
- El texto final sale también como evento `text` de la orden en curso (el trabajo del resumen), así que el subtítulo lo muestra igual que una respuesta.
- Al arrancar, `services.summary.recover_interrupted()` marca como `failed` (motivo `restart`) un resumen que quedó `running`.
- Pruebas: `uv run pytest -m integration tests/integration/test_summary_e2e.py` (FakeBrain, cassette de la redacción, sin conectores) y `uv run pytest tests/test_summary_service.py tests/test_summary_handlers.py tests/test_summary_compose.py tests/test_summary_assemble.py`.

## Voz (fase 6, feature 1, D-104)

- Las rutas de voz no pasan por la cola de órdenes: el texto que devuelve `/voice/transcribe` lo envía el frontend por la ruta normal `POST /command` (feature 3), así que tiene los mismos filtros.
- `services.voice.start()` carga los modelos en segundo plano desde el `lifespan`; el servidor arranca aunque falten (estado `unavailable`, motivo `models_missing`).
- Límites antes de decodificar: `Content-Length` por encima del tope se rechaza sin leer el cuerpo; sin esa cabecera, la lectura en streaming se corta en 1 MiB + 1 byte. El `{text}` de `/voice/speak` se lee con tope de 8 KiB. Un error del motor es `500 voice_error` con solo el nombre de la excepción en el log.
- Los logs solo llevan duraciones (`voice transcription done: 2.00 s of audio`) y estados. Nunca el texto transcrito, el texto a hablar ni el audio (hay un test con `caplog`).
- Pruebas: `uv run pytest tests/test_api_voice.py`; de punta a punta: `uv run pytest -m integration tests/integration/test_voice_e2e.py`.

## Escucha de la palabra de activación (fase 6B, D-125)

`WS /voice/listen?ticket=` (o `?token=`) es la ruta de `api/listen_ws.py`. La admisión es la de `/ws` (`admitted` en `ws.py`): un ticket de un solo uso (D-063) o el token (D-046), y `Host` y `Origin` los revisa el middleware. Sin admisión, cierre `1008` antes de `accept`.

Protocolo:

- Página → servidor: mensajes **binarios de 2560 bytes** (1280 muestras PCM16 little-endian, mono, 16 kHz, 80 ms) y textos JSON `{"type":"listen"}` (oye una orden sin la frase: seguimiento o clic; si se dice la frase, llega `wake` y la orden empieza de nuevo) y `{"type":"idle"}` (vuelve a esperar la frase).
- Servidor → página, JSON: `{"type":"wake"}`, `{"type":"speech_start"}`, `{"type":"speech_end","reason":"silence"|"limit"}`, `{"type":"no_speech"}`.
- Cierres: `1003` bloque o texto no válido (tamaño, JSON roto, demasiado grande o tipo desconocido); `1008` audio muy por encima del tiempo real (una ráfaga de 5 s se tolera; un rato sin audio no da crédito para una mayor); `1011` error del modelo (cierra solo esa sesión; el servidor sigue); `1013` la palabra no está lista (`GET /voice` dice `wake`); `4001` otra página tomó la escucha (gana la nueva: la vieja recibe `4001` y se cierra).
- Una sola escucha a la vez. Los tiempos salen de las muestras; el reloj solo mide la ráfaga.

Estados (`voice/listening.py`): `waiting` corre el detector solo mientras hay voz en la sala (una compuerta con Silero; los últimos 2 s se guardan en memoria y se puntúan al abrirla). `listening` corre el detector de habla: `speech_start` con 240 ms de voz; tras un `wake` se ignoran los primeros 320 ms; `speech_end` tras `silence_ms` de silencio o a los 30 s; `no_speech` si pasan `follow_up_ms` sin voz (6 s si `follow_up_ms` es 0 y vino de `wake`). Tras un `wake`, 2 s sin volver a detectar.

Los logs solo dicen que la escucha empezó, terminó y por qué (`voice listening started`, `voice order ended: silence`…). Nunca audio, puntuaciones ni tickets. Nada se guarda en disco.

Modelos: openWakeWord v0.5.1 (`melspectrogram`, `embedding_model`, `hey_jarvis_v0.1`) bajo **CC BY-NC-SA 4.0, solo uso no comercial**. No van al repo; `backend/scripts/download_wake_models.py` los baja a `models/wake/` y verifica tamaño y SHA-256. Silero VAD viene con `faster-whisper`.

Cambiar la frase: `voz.yaml` → `wake.model` nombra el archivo `models/wake/<nombre>.onnx`. Otra frase exige un modelo entrenado para ella, o un detector de frases libres (sherpa-onnx) detrás del mismo contrato `WakeDetector`; ninguno está hecho.

Pruebas: `uv run pytest tests/test_api_listen.py tests/test_voice_listening.py tests/test_voice_endpoint.py tests/test_voice_wake.py tests/test_voice_wake_service.py tests/test_voice_wake_factory.py tests/test_wake_download.py` (tardan unos 25 s por las pausas de tiempo real). La medición con los modelos reales es `uv run python scripts/wake_eval.py` (manual).
