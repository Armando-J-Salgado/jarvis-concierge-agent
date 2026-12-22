# frontend/src/news

Datos del panel de Noticias del dashboard (fase 3, plan § 6 y § 7; D-066, D-069).

- `model.ts`: la forma del panel tal como la envía el backend (`news/service.py`: `panel_data`). `parseNewsData` lee GET /news y el evento `panel` con panel `news`, descartando los titulares y temas mal formados uno por uno. El orden de los temas es el que llega.

Los titulares son texto de la web: se muestran como texto plano y su enlace pasa por `src/links/safeUrl.ts`. La pantalla está en `src/components/NewsPanel.tsx`.

Cómo probar (desde `frontend/`): `npx vitest run src/news src/components/NewsPanel.test.tsx`.
