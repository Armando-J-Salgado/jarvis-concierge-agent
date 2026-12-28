# frontend

El dashboard de Jarvis: React + TypeScript + Vite, Tailwind CSS y Framer Motion. La esfera es una esfera 3D de partículas (react-three-fiber y three, `src/orb/`, plan fase 6 § 5, D-105), con su respaldo 2D (`src/components/Sphere.tsx`) si no hay WebGL; sus colores se eligen en "Orb colors" y guardan en la PC (D-102). Detalles en `src/orb/README.md`.

**Qué muestra (fase 2, la esfera en la fase 6):** la distribución del wireframe (`docs/Wireframe/Dashboard.drawio.png`): Acciones y TO-DOs altos arriba, Noticias y Fechas más bajos abajo, con scroll interno en las listas largas; la esfera 3D al centro (estados `idle`, `listening`, `thinking` y `speaking`, con el selector "Orb colors" en su esquina) con la respuesta bajo ella. El pie, siempre en una fila, tiene la cuota, el aviso de la cola y el botón **Type an order**; la barra de órdenes (D-021) aparece encima de esa fila solo cuando se pide (D-112). En pantallas angostas la esfera va primero y el pie queda fijo abajo (D-108). Toda la UI va en inglés (D-051).

**Preguntas de correo en Acciones** (`src/components/ActionsPanel.tsx`, fase 4, D-082 y D-087): cada correo dudoso del triage aparece como pregunta, con remitente, asunto y fragmento como texto plano (nunca HTML ni enlaces automáticos), y tres botones: **Important**, **Informational** y **Junk** (`POST /actions/{id}/answer`). Responder ejecuta la acción con deshacer y crea una propuesta de regla ("Add to junk: sender ...") con **Accept** y **Reject**, como las demás propuestas.

**Acciones de correo con contexto y Keep** (`src/components/ActionsPanel.tsx`, `src/components/describeAction.ts`, D-091): cada acción de correo ejecutada se lee como texto plano `verbo · remitente — asunto · motivo`, por ejemplo `Moved to trash · PedidosYa — ¿Regalo de último momento? · Promotions`. Sin remitente (acciones anteriores o del chat), se muestra la descripción de siempre. **Keep** (`POST /actions/{id}/keep`, nombre accesible "Keep: <texto>") da por buena una acción ejecutada que se puede deshacer: sale del panel y ya no se deshace. **Keep all** (`POST /actions/keep-all`, en la parte superior del panel, cuando hay al menos una) hace lo mismo con todas las visibles y no toca preguntas ni propuestas. Ninguno llama a un conector.

**Panel de Fechas** (`src/components/DatesPanel.tsx`, modelo en `src/dates/`; plan § 7, D-067): los 7 días desde hoy agrupados por día en la zona del calendario principal (no la del navegador): "Today", "Tomorrow" y luego el día de la semana con la fecha; los de todo el día primero en su día; los de hoy que ya terminaron, atenuados; el nombre del calendario solo si no es el principal; botón **Meet** si hay enlace; un aviso por calendario que no se pudo leer. Vacío: "No events in the next 7 days". Al abrir carga `GET /dates` (solo caché); **Refresh** (`POST /dates/refresh`) lee Google Calendar, con su estado "Reading…", "Updated X min ago" o el error de su panel. Las escrituras y los deshacer llegan por el evento `panel` y se ven al instante.

**Panel de Noticias** (`src/components/NewsPanel.tsx`, modelo en `src/news/`; plan § 6 y § 7, D-066, D-069): los titulares agrupados por tema, en el orden del archivo de intereses; cada titular es un enlace con su dominio al lado; un tema con error muestra su aviso sin afectar a los demás. Sin leer: "News not read yet. Press Refresh.". Al abrir carga `GET /news`; **Refresh** (`POST /news/refresh`) es la única forma de buscar.

Los enlaces externos (Meet, el evento de Fechas, los titulares) solo se abren si son `http:` o `https:` (`src/links/safeUrl.ts`); si no, se muestran como texto sin enlace. Llevan `target="_blank"` y `rel="noopener noreferrer"`. Los títulos son texto plano: nunca `dangerouslySetInnerHTML`, y la CSP no cambia. Los dos Refresh comparten su hook en `src/refresh/` (estado de lectura, error por panel y "Updated X min ago").

**Panel de TO-DOs** (`src/components/TodosPanel.tsx`, datos en `src/todos/`; si el perfil no tiene fuentes de Notion lo dice; "The last Refresh failed; showing the last good read." solo si había una lectura buena, y "The last Refresh failed." si nunca la hubo): Today y Tomorrow (secciones apiladas), cada TO-DO con su nombre (como texto, nunca HTML), proyecto, marca **Overdue** y estado. Sin casillas (D-110): **Finish** lo pasa a `finished`; **Start** o **Pause** a `in_progress` o de vuelta a pendiente; deslizar a la derecha termina y a la izquierda comienza o pausa, solo al soltar pasado el umbral. Un TO-DO terminado ofrece **Reopen**, que devuelve el estado original (también después de recargar) y cancela el cambio. El contador "N changes to sync" (`aria-live="polite"`) va con el botón **Sync**, y "Updated X min ago" sale del mismo reloj que los demás paneles. Al abrir carga `GET /todos` (solo caché); **Refresh** (`POST /todos/refresh`) es la única forma de leer Notion (D-057). Cada cambio se muestra al instante y el backend lo corrige con el evento `panel` o con la respuesta de la API. Si una escritura responde 403 con `todos_writes_blocked` (production sin liberar, D-028), el motivo se muestra y los checks y Sync se deshabilitan. Un TO-DO terminado sin sincronizar sigue en su día (D-062).

Tras recargar, un TO-DO con cambio pendiente trae `original_status` (solo mientras hay un cambio), así que se puede desmarcar y el cambio se cancela. Sync queda deshabilitado mientras la cola no está `idle` y hasta que llega el resultado (una lectura del panel).

**Limpieza de la bandeja ("Inbox cleanup")** (`src/components/CleanupView.tsx`, modelo en `src/mail/`; plan § 7, D-088, D-089): un botón del encabezado abre una vista fuera de los cuatro paneles (un diálogo a pantalla completa; Escape la cierra y el foco vuelve al botón). Arriba va una línea con el resumen del último triage (GET /mail y el evento `panel` `mail`): "Last triage: … marked read, … moved to trash, … labeled, … doubtful." Después, una fila por categoría en el orden de D-088 (Promotions, Social, Updates, Primary) con su estado en texto y los botones que tocan según el estado: **Simulate**, **Resume** (reanuda la simulación o la ejecución según la fase en la que se cortó), **Review**, **Approve**, **Execute** (solo con la tanda aprobada) y **Undo batch** por cada lote ejecutado. **Review** abre la lista paginada de 50 en tres filtros (**Trash**, **Read**, **Label**) con remitente y asunto como texto plano; las casillas excluyen (solo con la tanda `simulated`) y **Exclude all on page** excluye la página. El avance llega en vivo por el evento `panel` `mail_cleanup` (con `aria-live="polite"`), y al abrir la vista se lee GET /mail/cleanup, así que una recarga la recupera. Una pausa (cuota sobre el 90 %, una página que no respondió, un reinicio) o un fallo se dicen con su motivo; un 403 o un 409 (por ejemplo `mail_not_released` en production, D-028) muestra su motivo en la fila sin romper la vista. La página no usa `dangerouslySetInnerHTML`.

**Resumen del triage** también va en esa vista. El botón **Inbox cleanup** no ocupa uno de los cuatro paneles.

**Resumen diario** (`src/components/Dashboard.tsx`, `src/components/SummaryView.tsx`, modelo en `src/summary/`; plan § 5, D-097): el botón **Daily summary** llama a `POST /summary`, muestra "Preparing…" y queda deshabilitado mientras hay uno en curso (también si el 409 `summary_running` viene del backend, sin error). Con `aria-live="polite"` el estado llega a los lectores de pantalla. Un resumen en `failed` devuelve el botón a su estado normal con un aviso corto. Al cargar, `GET /summary` recupera el último resumen; con uno `done`, **View summary** abre la vista "Summary" (un diálogo como "Inbox cleanup": Escape la cierra, el foco va al título al abrir y vuelve al botón al cerrar): las cinco secciones en orden con su detalle (los titulares son enlaces https), la lista "Informational email" de hoy, un aviso si salió de la plantilla de respaldo y un aviso dentro de cada sección cuya lectura falló. El texto del resumen llega al subtítulo como cualquier respuesta. Todo texto es plano.

Botones **Inbox cleanup** (siempre disponible), **Daily summary** y los **Refresh** de los paneles, que se deshabilitan mientras Jarvis trabaja.

**Aspecto de botones y paneles (D-106, plan fase 6 § 5):** todos los botones salen de `src/ui/Button.tsx` (`primary` solo para Send, Accept, Approve y Execute; `secondary` por defecto; `ghost` para Keep all, Orb colors, View summary y la paginación). Cada panel tiene una sola fila de encabezado: título, un estado breve (`meta`) y sus acciones (`actions`: Refresh, Keep all, Sync). Los colores del acento salen de la paleta de la esfera (`--jv-accent`, expuesto a Tailwind como `accent`); los avisos y errores no cambian. En 1536×674 la columna derecha reparte 3:2 entre TO-DOs y Fechas, y el pie es una tarjeta compacta: el campo con Send, y debajo la cuota con su barra de 4 px. Los textos siguen en inglés.

## Archivos clave

```
index.html                       marca <meta name="jarvis-token" content="__JARVIS_SLOT__">
vite.config.ts                   React, Tailwind, plugin de desarrollo, configuración de Vitest
vite/jarvisDevPlugin.ts          dev: proxy a 127.0.0.1:8765 y token desde data/session.token
src/main.tsx, src/App.tsx        arranque: lee el token de la página y crea el cliente HTTP
src/config/token.ts              lee el token del <meta> (nunca lo guarda)
src/api/client.ts                rutas HTTP (X-Jarvis-Token), ApiError, describeError
src/events/schema.ts             tipos del sobre de eventos v1 y parseEvent (ignora lo desconocido)
src/events/socket.ts             WebSocket con reconexión (backoff 500 ms → 10 s); pide un ticket antes de cada intento; 1008 = rechazado
src/state/reducer.ts             estado global (un reducer, sin librerías); `order-sent` limpia la respuesta y cuenta la orden; el evento `status` no borra la respuesta
src/state/DashboardProvider.tsx  dueño del WebSocket; contextos en src/state/contexts.ts; `useDashboardEvents` da cada evento en vivo a quien se suscribe (la voz)
src/voice/                       la voz: micrófono, frases, WAV, audio del navegador, Speaker y el hook useVoice (README propio)
src/components/                  Dashboard (el pie y la barra oculta), Sphere (respaldo 2D de la esfera), CommandBar (la barra de órdenes, oculta por defecto), QuotaBar (+ quota.ts), ActionsPanel, TodosPanel, DatesPanel, NewsPanel, Panel (encabezado con meta y actions; alto por contenido desde lg, D-116), MicButton (solo el icono del micrófono al centro de la esfera y ⓧ; D-115), MicWaves (las ondas que salen del micrófono al grabar) y micWaveMath.ts (su matemática pura), ReplyCaption (subtítulo de altura fija), VoiceToggle (silencio)
src/ui/                          Button (variantes primary, secondary, ghost), clases comunes de tarjetas, enlaces y encabezados, iconos SVG (README propio)
src/orb/                         la esfera 3D: Orb (3D o 2D), OrbScene (r3f), rig y shaders, estados, paleta y su selector, ondas, calidad (README propio)
orb-preview.html, src/orb/preview.tsx  vista previa de la esfera, solo con `npm run dev` (no entra en el build)
src/todos/model.ts               forma del panel de TO-DOs (GET /todos y evento panel), lectura tolerante
src/dates/model.ts               forma del panel de Fechas, agrupado por día en la zona del contrato (D-067)
src/news/model.ts                forma del panel de Noticias (temas y titulares), lectura tolerante
src/links/safeUrl.ts             safeHref: solo http(s) para los enlaces externos (D-069)
src/refresh/                     hook del Refresh por panel (usePanelRefresh), "updated X min ago" y el reloj inyectable
src/mail/model.ts                forma de GET /mail, de GET /mail/cleanup, de su página de mensajes y de sus eventos `panel`
src/components/CleanupView.tsx   la vista "Inbox cleanup" (diálogo): filas por categoría, revisión, exclusión, aprobación, ejecución y deshacer de lote
src/summary/model.ts             forma de GET /summary y del evento `panel` `summary` (lectura tolerante, las cinco secciones, hora y aviso `stale`)
src/components/SummaryView.tsx   la vista "Summary" (diálogo): las cinco secciones en orden, avisos de plantilla y de sección `stale`
src/state/reducer.ts             también el panel de TO-DOs: cambio optimista y originales de los cambios pendientes
playwright.config.ts             e2e: solo Chromium, baseURL del backend que arranca el script, sin trazas ni informe HTML
e2e/order-bar.spec.ts            la barra oculta: botón, `/`, Escape con borrador y foco (D-112)
e2e/helpers.ts                  openOrderBar y sendOrder: abren la barra antes de escribir una orden
e2e/todos.spec.ts                escenarios de plan § 9 (Refresh, marcar y sincronizar, cancelar, orden por la barra)
e2e/dates-news.spec.ts           escenarios de plan § 7 (Refresh de Fechas y de Noticias, orden con Meet al instante, deshacer)
e2e/voice.spec.ts                escenarios de la voz (plan fase 6 § 6): grabar y enviar, Space, cancelar, silencio, resumen con Stop speaking, altura de la esfera, sin errores de CSP; el micrófono es solo el icono (sin borde, fondo ni desenfoque, D-115) y sus ondas aparecen al grabar y se van al enviar o cancelar, y con movimiento reducido un anillo fijo; proyecto `voice` con micrófono falso
e2e/mail.spec.ts                 escenarios de plan § 7 de la fase 4 (triage, pregunta y regla, deshacer la papelera, limpieza de Promotions)
e2e/summary.spec.ts              escenarios de plan § 5 de la fase 5 (Preparing y un solo POST, texto en el subtítulo, View summary con sus cinco secciones, Escape)
e2e/layout.spec.ts               diseño de la fase 6 (D-106): titular y evento completos en 1536×674, pie ≤ 100 px, sin desborde a 1536, 1024 y 400 px, el acento de Send cambia con el preset Violet; paneles por contenido (D-116): sin scroll a 1536×864 con datos que caben, sin scroll de página ni panel fuera de su columna a 1536×674, 1366×600 y 1920×1080 con la barra abierta y cerrada, última tarjeta alcanzable, medidas iguales tras abrir y cerrar la barra, y con esfera 2D; capturas p6-panels-*
e2e/orb.spec.ts                 escenarios de plan § 5 de la fase 6 (la esfera aparece, una orden la pasa a thinking y vuelve a idle, el color cambia al instante y sobrevive a recargar, presets, Escape, altura y 400 px)
```

## Tipografía, barra oculta y vista angosta (fase 6)

- **Tipografía (D-109):** IBM Plex Sans para el texto y los controles (`--font-sans`) y Saira para el nombre, los títulos y lo que dice Jarvis (`--font-display`), en `@theme` de `src/index.css`. Las fuentes son de `@fontsource` (solo `latin` y `latin-ext`: IBM Plex Sans 400, 500 y 600; Saira 500 y 600) y se importan en `src/main.tsx`. `vite.config.ts` pone `build.assetsInlineLimit: 0`: ningún `.woff`/`.woff2` se incrusta como `data:` en el CSS (la CSP es `default-src 'self'`). Cuándo usar cada una: `src/ui/README.md`.
- **Barra para escribir oculta (D-112):** el pie es siempre una fila (la cuota, el aviso de la cola y el botón **Type an order**, `ghost`, con `aria-expanded` y `aria-controls="command-bar"`). La barra (`CommandBar`) aparece encima de esa fila con el foco en el campo, y el botón pasa a **Hide**. Empieza oculta en cada carga y no se guarda. Se abre con `/` (si ya está abierta, solo enfoca el campo) y se ignora la tecla si hay un `[role="dialog"]`, si el foco está en un campo de texto, con Ctrl, Alt o Meta, o mientras se graba. `Escape` en el campo la oculta y devuelve el foco al botón, sin cortar la voz. El borrador se conserva al ocultar. Tras enviar, la barra sigue abierta con el foco en el campo. Los avisos que piden escribir la orden (micrófono bloqueado, ausente o que no arrancó, voz no disponible) traen un botón **Type instead** que abre la barra; no sale con "Voice loading…" ni con la barra abierta.
- **Vista angosta (D-108):** en `<main>` la esfera va primero en el DOM; desde `lg` cada columna se coloca con `lg:col-start-*` y `lg:row-start-1`, sin cambiar la vista de escritorio. El pie es `sticky` abajo, con fondo casi opaco. El encabezado envuelve sus botones a otra fila a 390 px.
- **Vistas:** "Summary" tiene `max-w-5xl`, en `lg` dos columnas (`columns-2` con `break-inside-avoid`) y los estados de los TO-DOs como `Tag` ("In progress", "Pending", "Finished"). "Inbox cleanup" tiene `max-w-4xl`.
- **Textos:** `updatedAgo` (`src/refresh/updated.ts`) da "Updated just now" o "Updated 5 min ago" también en los TO-DOs. El texto informativo va en `text-slate-400` (contraste de 4.5:1 sobre el fondo oscuro).

## De dónde sale el token

El backend escribe un token nuevo en cada arranque en `data/session.token` (D-046) y lo entrega en `GET /` dentro de `<meta name="jarvis-token">` (D-058). La página lo lee del `<meta>` y lo usa solo en la cabecera `X-Jarvis-Token`. No se guarda en `localStorage` ni se escribe en la consola o en logs.

**Cómo se autentica el WebSocket (D-063):** antes de cada intento de conexión, el front pide `POST /ws/ticket` (con el token en la cabecera) y abre `/ws?ticket=<ticket>`. El ticket vale una vez y caduca a los 30 s, así que el token nunca va en una URL ni en la consola del navegador. Si `POST /ws/ticket` responde 401, el token ya no vale y el panel dice "Session expired — reload the page". Un fallo de red al pedir el ticket mantiene el backoff (500 ms → 10 s).

## Cómo correr

**Producción (la que usa Jarvis):** desde `frontend/`, una vez y cada vez que cambie el front:

```powershell
npm ci
npm run build          # tsc --noEmit + vite build → dist/
```

Luego, desde `backend/`, `uv run python -m jarvis` y abrir `http://127.0.0.1:8765/`. El backend sirve `dist/` con el token. Si no hay build, `GET /` responde 503 con `Dashboard not built: run npm run build in frontend/`; la API sigue funcionando.

**Desarrollo (con recarga en caliente):** con el backend arrancado, desde `frontend/`:

```powershell
npm run dev            # http://localhost:5173
```

Usa `localhost:5173` (no `127.0.0.1:5173`): el backend solo acepta ese Origin de desarrollo (D-046). El plugin de Vite lee el token en cada carga de página, así que si reinicias el backend basta con recargar. Si `data/session.token` no existe, la página avisa "No session token in this page".

## Cómo probar

Desde `frontend/`:

```powershell
npx eslint .
npx tsc --noEmit
npx vitest run         # reducer, eventos, cliente WS (falso), cuota, acciones, TO-DOs, Fechas, Noticias, correo y limpieza, barra de órdenes (oculta, `/`, Escape), proveedor, esfera y selector de colores
```

Tests de las acciones de correo y Keep (desde `frontend/`): `npx vitest run src/components/ActionsPanel.test.tsx src/components/describeAction.test.ts`.

Tests de la esfera (desde `frontend/`): `npx vitest run src/orb src/components/Sphere`.

Tests del botón y del encabezado de los paneles (desde `frontend/`): `npx vitest run src/ui src/components/Panel.test.tsx`.

Tests de la limpieza de la bandeja (desde `frontend/`): `npx vitest run src/mail src/components/CleanupView.test.tsx src/components/Dashboard.test.tsx`.

Tests del resumen diario (desde `frontend/`): `npx vitest run src/summary src/components/SummaryView.test.tsx src/components/Dashboard.test.tsx src/state src/api`.

Tests de la voz (desde `frontend/`): `npx vitest run src/voice src/components/MicButton.test.tsx src/components/MicWaves.test.tsx src/components/micWaveMath.test.ts src/components/ReplyCaption.test.tsx src/components/VoiceToggle.test.tsx src/components/Dashboard.test.tsx src/state src/api`.

Tests del micrófono y sus ondas (desde `frontend/`): `npx vitest run src/components/MicButton.test.tsx src/components/MicWaves.test.tsx src/components/micWaveMath.test.ts`.

Las pruebas unitarias no tocan el backend ni conectores: el WebSocket y la API son falsos (`src/test/fakeApi.ts`, `FakeSocket`). El plugin de Vite se prueba en `vite/jarvisDevPlugin.test.ts`. Vitest solo recoge `src/**` y `vite/**`; no recoge `e2e/`.

### E2E con Playwright

`e2e/` lo corre Playwright (solo Chromium). No se ejecuta solo: el script de QA arranca un backend con FakeBrain sobre una carpeta de datos temporal y pasa su URL:

```powershell
npm ci                                # una vez: instala @playwright/test desde el lockfile
npx playwright install chromium       # una vez: descarga el navegador
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 2          # -Headed para ver el navegador
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 3          # Fechas, Noticias y, con los mismos datos, TO-DOs
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 4          # correo (mail.spec.ts), y todos los de las fases 2 y 3
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 5          # resumen diario (summary.spec.ts), y todos los de las fases 2 a 4
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 6          # esfera (orb.spec.ts), y todos los de las fases 2 a 5
```

El script reconstruye `dist/` si falta o es más viejo que `src/`, elige un puerto libre entre 8801 y 8810 (no toca el 8765 de un Jarvis real), prepara la carpeta temporal con `backend/tests/seed_e2e.py` (configuración de prueba con IDs ficticios, cassettes del FakeBrain y las bases observadas), arranca el backend con `JARVIS_BRAIN=fake` y lo detiene siempre. Códigos: 0 verde, 1 fallas, 2 entorno no listo. Para correr Playwright a mano con un backend ya arrancado: `JARVIS_E2E_BASE_URL=http://127.0.0.1:<puerto> npx playwright test`.

Artefactos: solo capturas de las fallas, en `frontend/test-results/` (ignorada por Git). No hay trazas ni informe HTML: una traza guarda las cabeceras de cada petición, y ahí viaja el token (D-046). La carpeta temporal (con el token y la base) se borra al terminar.

## Sesión caducada

Cuando el WebSocket se cae, el cliente pide un ticket nuevo antes de reconectar. Si `POST /ws/ticket` responde **401** (token rechazado, por ejemplo tras reiniciar el backend) deja de reintentar y muestra "Session expired — reload the page" con un botón **Reload**. Cualquier otra respuesta, o un fallo de red, mantiene el reintento con backoff (500 ms → 10 s). La sonda antigua (`GET /quota` tras cada caída) se quitó: el ticket ya es la comprobación del token.

## Límites conocidos

- Un handshake rechazado por el backend llega al navegador como **1006**, no 1008; por eso el token se comprueba con `POST /ws/ticket` antes de cada intento y no con el cierre del socket.
