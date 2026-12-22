# frontend/src/dates

Datos del panel de Fechas del dashboard (fase 3, plan § 7; D-067, D-071).

- `model.ts`: la forma del panel tal como la envía el backend (`dates/service.py`: `panel_data`). `parseDatesData` lee GET /dates y el evento `panel` con panel `dates`, y descarta los eventos y calendarios mal formados uno por uno. Si la zona no es IANA usa UTC y si la ventana no se entiende queda en `null`; nunca lanza.
- `groupByDay(data, now)`: los eventos de los 7 días agrupados por día en la **zona del contrato** (`timezone`), nunca la del navegador. Etiquetas "Today", "Tomorrow" y luego día de la semana con la fecha. Los de todo el día (con `end` exclusivo) van primero en su día y aparecen en cada día que cubren dentro de la ventana. Los de hoy que ya terminaron llevan `past` (se atenúan). El nombre del calendario solo se muestra si no es el principal.
- `windowDays`, `dayKeyOf`, `addDays`: aritmética de días civiles, sin zona del navegador.
- `calendarsWithError`: los calendarios que no se pudieron leer (un aviso, sin ocultar los demás).

La pantalla está en `src/components/DatesPanel.tsx`. Los enlaces (Meet, el evento) pasan por `src/links/safeUrl.ts`; el Refresh, por `src/refresh/`.

Cómo probar (desde `frontend/`): `npx vitest run src/dates src/components/DatesPanel.test.tsx`.
