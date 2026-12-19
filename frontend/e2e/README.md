# frontend/e2e

Escenarios e2e del panel de TO-DOs (plan § 9) con Playwright, solo Chromium.

- `todos.spec.ts`: (a) Refresh muestra los TO-DOs de Hoy y Mañana y la hora de lectura; (b) marcar, recargar (sigue marcado, "1 change to sync"), Sync (contador a 0, el TO-DO deja de verse, la acción aparece con deshacer); (c) desmarcar antes de sincronizar cancela el cambio, con teclado; (e) tras recargar, desmarcar cancela el cambio; (d) una orden por la barra se responde bajo la esfera; (f) ningún WebSocket que abre la página lleva el token en su URL (D-063). Corren en serie: cada una usa lo que dejó la anterior.

Los datos (IDs ficticios, cassettes del FakeBrain) los escribe `backend/tests/seed_e2e.py` en una carpeta temporal. No se ejecuta sola: `powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 2` arranca el backend y pasa su URL en `JARVIS_E2E_BASE_URL`. Configuración: `frontend/playwright.config.ts`. Sin trazas ni informe HTML (el token viaja en las cabeceras de las trazas).
