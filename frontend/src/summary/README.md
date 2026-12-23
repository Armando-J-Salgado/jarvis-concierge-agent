# frontend/src/summary

El modelo del resumen diario en el front (fase 5, plan § 5, D-097): la forma de `GET /summary` y del evento `panel` con `panel: "summary"`, leída de forma tolerante. El backend (`backend/src/jarvis/summary/README.md`) arma las cinco secciones y guarda el resumen; aquí solo se lee y se muestra.

## Archivos clave

- `model.ts`: `parseSummaryData` (incluye `informational` y el `url` de cada titular; cualquier cosa que no sea un resumen se lee como `status: "none"`; un ítem mal formado se descarta), `SECTION_ORDER` (Today, Important email, TO-DOs, Mail cleanup, News: `dates`, `mail`, `todos`, `cleanup`, `news`), `formatSummaryTime` (HH:MM local del `created_at`) y `staleText` (el aviso de una sección cuya lectura falló).
- `model.test.ts`: lectura tolerante, estados, hora y aviso de sección `stale`.

## Reglas

- Todo texto llega como texto plano y se muestra como texto (D-051): nada de HTML. Un titular es un enlace solo si su `url` es http(s) (`src/links/safeUrl.ts`, D-069); si no, es texto. Los correos informativos de hoy (`informational`, D-096) van en su propia sección, como texto.
- `GET /summary` se lee al cargar el dashboard (`Dashboard.tsx`), para el enlace "View summary". El evento `panel` `summary` trae el mismo cuerpo, al empezar (`running`) y al terminar (`done` o `failed`); el reducer (`src/state/reducer.ts`) lo guarda en `summary`.
- Un `GET` nunca termina un inicio en curso del botón: solo el evento `panel` (done o failed) o un error de `POST /summary` que no sea 409.

## Cómo probar

Desde `frontend/`:

```powershell
npx vitest run src/summary src/components/SummaryView.test.tsx src/components/Dashboard.test.tsx src/state src/api
```
