# frontend/src/refresh

Lo que comparten los paneles de Fechas y Noticias para su Refresh (fase 3, D-071).

- `usePanelRefresh.ts`: el hook del control Refresh. Pide la lectura, espera a que llegue el resultado (cuenta las lecturas del panel) y muestra el error de la petición solo en su panel. No cambia el panel de TO-DOs, que tiene su propia lógica.
- `updated.ts`: `updatedAgo(updatedAt, now)` da "updated 5 min ago" (en inglés, D-051) o `null` antes de la primera lectura. El reloj entra por parámetro para los tests.

Cómo probar (desde `frontend/`): `npx vitest run src/refresh src/components/DatesPanel.test.tsx src/components/NewsPanel.test.tsx`.
