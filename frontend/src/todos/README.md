# frontend/src/todos

Datos y gesto del panel de TO-DOs del dashboard (plan § 9, fase 2; D-110 en la fase 6).

- `model.ts`: la forma del panel tal como la envía el backend (`todos/service.py`: `_panel_item` y `panel_data`). `parseTodosData` lee GET /todos y el evento `panel` descartando los ítems mal formados uno por uno. La hora de la última lectura la da `refresh/updated.ts` (`updatedAgo`, "Updated X min ago"). `changesText` da el texto del contador ("1 change to sync").
- `swipe.ts`: la lógica pura del gesto de deslizar (D-110), sin React. `swipeThreshold(width)` es el umbral (35 % del ancho de la tarjeta, como máximo 120 px). `swipeAction(offset, width, status)` dice qué acción nombra el arrastre (`finish`, `start` o `pause`, o `null`) y si ya está `armed` (llegó al umbral y soltar la aplica).

Los cambios optimistas y los originales de los cambios pendientes viven en `src/state/reducer.ts`. La pantalla está en `src/components/TodosPanel.tsx` y cada TO-DO en `src/components/TodoCard.tsx`.

## Botones y gesto

Un TO-DO no tiene casilla. Sus botones (`Button` `sm`) dependen de su estado:

| Estado | Botones | Cambio |
| --- | --- | --- |
| `pending` | "Start", "Finish" | `in_progress`, `finished` |
| `in_progress` | "Pause", "Finish" | `pending`, `finished` |
| `finished` | "Reopen" | el estado original (D-062) |

Los nombres accesibles son "Start <nombre>", "Pause <nombre>", "Finish <nombre>" y "Reopen <nombre>". "Start" y "Pause" son el mismo `<button>`, y "Finish" y "Reopen" ocupan el mismo lugar, así el foco no se pierde al cambiar. "Reopen" va deshabilitado si no se conoce el original. Con escrituras bloqueadas no hay botones ni gesto.

El gesto (`TodoCard.tsx`, con framer-motion): arrastrar a la derecha termina; a la izquierda comienza (un pendiente) o pausa (en curso). Detrás aparece el fondo de la acción (esmeralda "Finish" a la izquierda; cian "Start" y ámbar "Pause" a la derecha), con intensidad según el desplazamiento; al alcanzar el umbral (`armed`) sube de tono y el icono crece (no con reduced-motion). Soltar antes del umbral no hace nada; la tarjeta vuelve a su sitio. Un gesto llama una vez a la misma función que el botón. El arrastre mueve un `MotionValue`, sin un render de React por cuadro. Un TO-DO terminado no tiene gesto. El texto no se selecciona mientras se arrastra, y la tarjeta se recorta dentro de su fila (no hay desplazamiento horizontal).

Las etiquetas, en este orden y pueden salir varias: "Overdue" (rosa, si no está terminado), "In progress" (cian), "Finished" (esmeralda) y "To sync" (ámbar). Un pendiente sin más no lleva etiqueta.

## Cómo probar

Desde `frontend/`: `npx vitest run src/todos src/components/TodosPanel.test.tsx src/components/TodoCard.test.tsx`. El gesto con ratón y el teclado: `powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 6` (`e2e/todos.spec.ts`).
