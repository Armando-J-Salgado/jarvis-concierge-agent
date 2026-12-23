# frontend/e2e

Escenarios e2e del panel de TO-DOs (plan § 9) con Playwright, solo Chromium.

- `todos.spec.ts`: (a) Refresh muestra los TO-DOs de Hoy y Mañana y la hora de lectura; (b) marcar, recargar (sigue marcado, "1 change to sync"), Sync (contador a 0, el TO-DO deja de verse, la acción aparece con deshacer); (c) desmarcar antes de sincronizar cancela el cambio, con teclado; (e) tras recargar, desmarcar cancela el cambio; (d) una orden por la barra se responde bajo la esfera; (f) ningún WebSocket que abre la página lleva el token en su URL (D-063). Corren en serie: cada una usa lo que dejó la anterior.

- `dates-news.spec.ts` (fase 3, plan § 7): (a) Refresh de Fechas muestra los eventos de mañana, con su enlace Meet; (b) Refresh de Noticias muestra los titulares de cada tema, con `target="_blank"` y `rel="noopener noreferrer"`; (c) la orden "schedule a meeting tomorrow at 10 with Meet" hace aparecer el evento en Fechas sin recargar (un marcador en `window` lo demuestra); (d) deshacer en Acciones lo quita. (d) no vuelve a leer el calendario: el evento está en la caché que escribió (c).

- `mail.spec.ts` (fase 4, plan § 7): (a) la orden "revisa mi correo" triajea el lote sembrado y la vista de limpieza muestra el resumen; (b) una pregunta sobre un correo dudoso se responde "Junk" y su regla propuesta se acepta, y Acciones la muestra como aceptada; (c) deshacer una papelera del triage desde Acciones; (d) Promotions: simular, excluir uno, aprobar, ejecutar, ver "Executed" y deshacer el lote (su botón desaparece). Los conteos de (d) se leen de la vista, no se fijan. Corren en serie y después de (a)–(c) el lote ya está escrito en el FakeBrain.

Los datos (IDs ficticios, cassettes del FakeBrain) los escribe `backend/tests/seed_e2e.py` en una carpeta temporal. No se ejecuta sola: `powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 2` (o `-Phase 3`, o `-Phase 4`, que corre todos los escenarios) arranca el backend y pasa su URL en `JARVIS_E2E_BASE_URL`. Configuración: `frontend/playwright.config.ts`. Sin trazas ni informe HTML (el token viaja en las cabeceras de las trazas).
