# frontend

El dashboard de Jarvis: React + TypeScript + Vite, Tailwind CSS y Framer Motion. La esfera es provisional y 2D; la 3D (react-three-fiber) llega en una fase posterior y no está instalada.

**Qué muestra (fase 2, feature "dashboard base"):** la distribución del diseño (diseño § 8): Acciones a la izquierda, TO-DOs a la derecha (solo el marco, con el estado vacío "No TO-DOs loaded yet"), Noticias y Fechas abajo ("Available in a later phase"), la esfera al centro con la respuesta bajo ella, la barra de órdenes debajo (D-021) y la barra de cuota. Botones **Refresh** (en el panel de TO-DOs, `POST /todos/refresh`, deshabilitado mientras Jarvis trabaja) y **Daily summary** (deshabilitado hasta su fase). Toda la UI va en inglés (D-051).

## Archivos clave

```
index.html                       marca <meta name="jarvis-token" content="__JARVIS_SLOT__">
vite.config.ts                   React, Tailwind, plugin de desarrollo, configuración de Vitest
vite/jarvisDevPlugin.ts          dev: proxy a 127.0.0.1:8765 y token desde data/session.token
src/main.tsx, src/App.tsx        arranque: lee el token de la página y crea el cliente HTTP
src/config/token.ts              lee el token del <meta> (nunca lo guarda)
src/api/client.ts                rutas HTTP (X-Jarvis-Token), ApiError, describeError
src/events/schema.ts             tipos del sobre de eventos v1 y parseEvent (ignora lo desconocido)
src/events/socket.ts             WebSocket con reconexión (backoff 500 ms → 10 s); 1008 = token rechazado
src/state/reducer.ts             estado global (un reducer, sin librerías)
src/state/DashboardProvider.tsx  dueño del WebSocket; contextos en src/state/contexts.ts
src/components/                  Dashboard, Sphere, CommandBar, QuotaBar (+ quota.ts), ActionsPanel, TodosPanel, Panel
```

## De dónde sale el token

El backend escribe un token nuevo en cada arranque en `data/session.token` (D-046) y lo entrega en `GET /` dentro de `<meta name="jarvis-token">` (D-058). La página lo lee del `<meta>`, lo usa en la cabecera `X-Jarvis-Token` y en la query del WebSocket (`/ws?token=`, que es lo que exige el backend). No se guarda en `localStorage`, no se escribe en la consola ni en logs. Nota: la query del WebSocket aparece en la URL que ve el navegador; es el formato que el backend espera.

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
npx vitest run         # reducer, eventos, cliente WS (falso), cuota, acciones, barra de órdenes, proveedor
```

Las pruebas no tocan el backend ni conectores: el WebSocket y la API son falsos (`src/test/fakeApi.ts`, `FakeSocket`). El plugin de Vite se prueba en `vite/jarvisDevPlugin.test.ts`. El E2E con Playwright llega en la feature de TO-DOs (`tools/qa-analysis/run-e2e.ps1`).

## Sesión caducada

Cuando el WebSocket se cae sin haber abierto, o con 1006, el cliente pide `GET /quota` con el token. Si responde **401** (token rechazado, por ejemplo tras reiniciar el backend) deja de reintentar y muestra "Session expired — reload the page" con un botón **Reload**. Cualquier otra respuesta, o un fallo de red, mantiene el reintento con backoff (500 ms → 10 s).

## Límites conocidos

- Un handshake rechazado por el backend llega al navegador como **1006**, no 1008; por eso la sonda de `GET /quota` es la que distingue el token rechazado.
