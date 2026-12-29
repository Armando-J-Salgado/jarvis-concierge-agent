# frontend/src/components

Los componentes del dashboard: los paneles, el micrófono, la barra de órdenes y el pie.

- `Dashboard.tsx`: la página. Tres columnas desde `lg`: Actions y News a la izquierda, la esfera en medio y TO-DOs y Dates a la derecha. Los paneles de cada columna se reparten la altura por su contenido (clases `jv-panel-top` y `jv-panel-bottom`, definidas en `src/index.css`, D-116). Pie con la cuota, la cola y "Type an order" (D-112).
- `Panel.tsx`: el panel de vidrio con su encabezado (título, `meta` y `actions`).
- `MicButton.tsx`: el micrófono al centro de la esfera (D-103, D-115). Es solo el icono de 30 px, sin borde, fondo ni desenfoque, con una sombra oscura para leerlo sobre las partículas. Mientras graba, muestra `MicWaves` y el icono de enviar. ⓧ cancela o silencia, también solo icono.
- `MicWaves.tsx`: tres anillos que salen del borde del icono al grabar, en `--jv-primary` y `--jv-secondary`. Cada cuadro lee el volumen con `requestAnimationFrame` y escribe `transform` y `opacity` directamente (sin estado de React). Con movimiento reducido, un anillo fijo cuya opacidad sigue el volumen.
- `micWaveMath.ts`: la matemática de las ondas (progreso, escala, opacidad y suavizado del nivel), funciones puras.
- `ActionsPanel.tsx`, `NewsPanel.tsx`, `TodosPanel.tsx`, `DatesPanel.tsx`, con sus tarjetas (`ActionCard`, `TodoCard`) y su modelo en las carpetas `src/todos/`, `src/dates/` y `src/news/`.
- `CommandBar.tsx`, `ActivityLabel.tsx` (la etiqueta bajo la esfera: qué hace Jarvis, en una línea de altura fija, D-121), `ReplyCaption.tsx` (el subtítulo tipo letra: cada pieza aparece al empezar a sonar, la que suena clara y las anteriores en gris, sigue la voz, «Show the text» y la marca de «sigue preparando», D-120; el texto entero en silencio, sin voz o al pedirlo), `captionFade.ts` (puro: los tiempos del desvanecido, D-119), `VoiceToggle.tsx`, `WakeToggle.tsx` (el interruptor "Hey Jarvis" junto a Mute, con su línea de estado: qué escucha o por qué no, fase 6B), `QuotaBar.tsx`, `Sphere.tsx` (respaldo 2D de la esfera), `SummaryView.tsx`, `CleanupView.tsx`.

## Cómo probar

Desde `frontend/`:

- `npx vitest run src/components` (todos los componentes).
- Micrófono y ondas: `npx vitest run src/components/MicButton.test.tsx src/components/MicWaves.test.tsx src/components/micWaveMath.test.ts`.
- Paneles: `npx vitest run src/components/Dashboard.test.tsx src/components/Panel.test.tsx`; el reparto de altura se mide en el e2e (`e2e/layout.spec.ts`), porque depende del navegador.
- De punta a punta: `powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 6` (desde la raíz).
