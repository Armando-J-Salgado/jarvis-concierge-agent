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

## Smoke del lote exacto (feature 3, fase 2)

- `exact_batch_smoke.py`: arma un lote exacto con Haiku sobre el sandbox de staging (lee `config/staging/fuentes-notion.yaml`): `notion-fetch` de la base de TO-DOs y de la de Projects, una consulta de filas de cada data source (TO-DOs con filtro de estado y `limit 100`) y el stub `mcp__jarvis__todos_list`. Imprime solo nombres de herramienta, la decisión del filtro (`allowed`, `rule`), si cada llamada se ejecutó y cuántas filas devolvió cada consulta. Nunca imprime contenido (D-050).

```powershell
uv run python scripts/exact_batch_smoke.py --dry-run   # solo imprime el plan; no arranca el cerebro
uv run python scripts/exact_batch_smoke.py             # corre el lote real (cuenta personal, staging; gasta cuota y usa conectores)
```

El `--dry-run` no toca conectores ni gasta cuota. La corrida real usa los conectores de Notion: solo la hace el Orchestrator o el usuario, nunca el Coder.
