# scripts

Utilidades manuales del backend. No corren en CI ni en `pytest`.

## Archivos

- `brain_smoke.py`: primera prueba real del cerebro (feature 3). Envía dos órdenes en staging con config vacía (una lectura de calendario y un intento de enviar correo) con la cuenta personal (`CLAUDE_CONFIG_DIR`, sin API key). Imprime solo tipos de evento, herramientas, decisiones y cuota; nunca el texto de las respuestas.

## Cómo correr

Desde `backend/` (PowerShell):

```powershell
uv run python scripts/brain_smoke.py
```

Gasta cuota de la cuenta personal (unas pocas órdenes con Sonnet). Ver `src/jarvis/brain/README.md`, sección de smoke manual.
