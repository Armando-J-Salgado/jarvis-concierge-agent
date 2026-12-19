# frontend/src/todos

Datos del panel de TO-DOs del dashboard (plan § 9, fase 2).

- `model.ts`: la forma del panel tal como la envía el backend (`todos/service.py`: `_panel_item` y `panel_data`). `parseTodosData` lee GET /todos y el evento `panel` descartando los ítems mal formados uno por uno. `formatUpdatedAt` da la hora local "HH:MM" de la última lectura. `changesText` da el texto del contador ("1 change to sync").

Los cambios optimistas y los originales de los cambios pendientes viven en `src/state/reducer.ts`. La pantalla está en `src/components/TodosPanel.tsx`.

Cómo probar (desde `frontend/`): `npx vitest run src/todos src/components/TodosPanel.test.tsx`.
