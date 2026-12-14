# tools

Herramientas de desarrollo. No forman parte de Jarvis en ejecución.

| Ruta | Para qué | Llega con |
| --- | --- | --- |
| `env-check.ps1` | Comprueba que el entorno tenga todo lo necesario | Comprobación de entorno (fase 0) |
| `ci/` | `gitleaks.ps1` (revisión local de secretos) y `protect-branches.ps1` | CI con security gate (fase 0) |
| `qa-analysis/` | Scripts e2e y de integración, smoke manual y reportes del Reviewer | Carpeta de QA (fase 0) |
| `spikes/` | Pruebas técnicas desechables (cerebro, voz). Sus resultados crudos están ignorados por Git | Spikes (fase 0) |
