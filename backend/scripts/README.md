# scripts

Utilidades manuales del backend. No corren en CI ni en `pytest`.

## Archivos

- `brain_smoke.py`: primera prueba real del cerebro (feature 3). Envía dos órdenes en staging con config vacía (una lectura de calendario y un intento de enviar correo) con la cuenta personal (`CLAUDE_CONFIG_DIR`, sin API key). Imprime solo tipos de evento, herramientas, decisiones y cuota; nunca el texto de las respuestas.

- `download_wake_models.py`: baja los tres modelos de la palabra de activación (openWakeWord v0.5.1) a `models/wake/` y verifica tamaño y SHA-256 de cada uno (fase 6B). No toca los que ya están bien; si uno no coincide, lo borra y sale con código 1. Licencia CC BY-NC-SA 4.0, solo uso no comercial. Uso desde `backend/`: `uv run python scripts/download_wake_models.py [--models-dir <carpeta>]`.

- `wake_eval.py`: evaluación manual de la palabra (fase 6B). Sintetiza con Kokoro las frases de `tools/spikes/wake` y mide: cuántas veces se detecta "Hey Jarvis" y cuántos falsos aciertos hay, con la compuerta de voz encendida y apagada, y el procesador en silencio y con voz (porcentaje de un núcleo). No guarda audio ni imprime puntuaciones; tarda menos de un minuto. Sale con código 2 si faltan modelos. No corre en CI. Uso desde `backend/`: `uv run python scripts/wake_eval.py`.

- `voice_eval.py`: evaluación manual de la voz (fase 6, feature 1). Sintetiza cinco frases en inglés con Kokoro, las transcribe con `small` (y con `small.en` si está en `models/whisper-small-en/`) e imprime el WER aproximado y la latencia. No baja nada salvo con `--download-small-en`. Sale con código 2 si faltan los modelos. No corre en CI. Ver `src/jarvis/voice/README.md`.

## Cómo correr

Desde `backend/` (PowerShell):

```powershell
uv run python scripts/brain_smoke.py
```

Gasta cuota de la cuenta personal (unas pocas órdenes con Sonnet). Ver `src/jarvis/brain/README.md`, sección de smoke manual.

## Smoke del lote exacto (feature 3, fase 2)

- `exact_batch_smoke.py`: arma un lote exacto con Haiku sobre el sandbox de staging (lee `config/staging/fuentes-notion.yaml`): `notion-fetch` de la base de TO-DOs y de la de Projects, una lectura de la vista guardada "Jarvis · Open" de cada base (modo `view`, `open_view_url` de `fuentes-notion.yaml`, D-060) y el stub `mcp__jarvis__todos_list`. Imprime solo nombres de herramienta, la decisión del filtro (`allowed`, `rule`), si cada llamada se ejecutó y cuántas filas devolvió cada consulta. Nunca imprime contenido (D-050).

```powershell
uv run python scripts/exact_batch_smoke.py --dry-run   # solo imprime el plan; no arranca el cerebro
uv run python scripts/exact_batch_smoke.py             # corre el lote real (cuenta personal, staging; gasta cuota y usa conectores)
```

El `--dry-run` no toca conectores ni gasta cuota. La corrida real usa los conectores de Notion: solo la hace el Orchestrator o el usuario, nunca el Coder.
