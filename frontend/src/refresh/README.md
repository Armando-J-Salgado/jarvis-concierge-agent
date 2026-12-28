# frontend/src/refresh

Lo que comparten los paneles de Fechas y Noticias para su Refresh (fase 3, D-071).

- `usePanelRefresh.ts`: el hook del control Refresh. Pide la lectura, espera a que llegue el resultado (cuenta las lecturas del panel) y muestra el error de la petición solo en su panel. Recibe `commandErrors` del reducer: si el job de **su** Refresh falla (el backend manda un `error` con ese `command_id` y no manda `panel`), deja de esperar y muestra `REFRESH_FAILED"The refresh failed. Try again.", sin el texto del backend (D-050). Otros comandos no le afectan.
- El panel de TO-DOs usa su propia espera (no el hook), pero muestra la misma frase cuando falla el job de su Refresh.
- `updated.ts`: `updatedAgo(updatedAt, now)` da "Updated 5 min ago" (en inglés, D-051) o `null` antes de la primera lectura. El reloj entra por parámetro para los tests.

Cómo probar (desde `frontend/`): `npx vitest run src/refresh src/components/DatesPanel.test.tsx src/components/NewsPanel.test.tsx src/components/TodosPanel.test.tsx`.
