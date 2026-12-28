# spikes

Pruebas técnicas **desechables** de la fase 0. No son código de producción y no pasan por los linters del backend. Sus conclusiones viven en `DECISIONS.md` (sección "Resultados de spikes"). Los resultados crudos van a `results/`, ignorada por Git porque puede contener datos personales.

## brain/ — spike del cerebro (D-029 a D-033)

Cada script es un script de uv con dependencias inline. Se corre desde `tools/spikes/brain/` con `uv run --python 3.12 <script>`. Los scripts abortan si `ANTHROPIC_API_KEY` está definida y fijan `CLAUDE_CONFIG_DIR` a la cuenta personal.

| Script | Pregunta |
| --- | --- |
| `sdk_probe.py` | ¿Suscripción? ¿Qué carga el `init` (skills, agentes, plugins, MCP)? ¿Datos de cuota? Con `--cwd <dir> --only-project` prueba un runtime fuera del repo |
| `isolation_probe.py` | Runtime con `setting_sources=[]` y skills como plugin local |
| `connector_probe.py [config…]` | Prueba funcional: ¿el cerebro llama a Calendar (`list_events`) en cada configuración de aislamiento? |
| `block_probe.py [caso…]` | Bloqueo de herramientas: callback, `disallowed_tools`, hook `PreToolUse` y callback junto con `allowed_tools` |
| `read_probe.py` | Lectura mínima de Gmail y Notion; ¿qué workspace de Notion está conectado? |
| `websearch_probe.py [--single]` | Fase 3 (Noticias): ¿qué forma tiene el `tool_response` de `WebSearch` en el hook `PostToolUse` (o en el stream si el hook no dispara)? Dos búsquedas fijas con Haiku, solo `WebSearch`. Guarda `results/websearch_raw.json`, `results/websearch_stream_raw.json` y `results/websearch_shape.json` (solo tipos, sin contenido) y no imprime contenido. Correr desde `backend/`: `uv run python ../tools/spikes/brain/websearch_probe.py` (`--single` hace una sola búsqueda). Gasta cuota; lo corre el Orchestrator. Sale con 1 si no hubo llamada o resultado |

`runtime_probe/` es el `cwd` de prueba y `runtime_plugin/` el plugin local con el skill trivial `ping`.

**Seguridad:** solo se usan herramientas de lectura. El bloqueo se prueba con Calendar `list_events`, nunca con herramientas de envío.

## voice/ — spike de voz (Whisper para oír, Kokoro para hablar)

`voice_probe.py` es un script de uv (Python 3.12, sin PyTorch). Descarga a `models/` lo que falte, sintetiza la frase de prueba con la voz `ef_dora` (`lang="es"`), la transcribe con faster-whisper (`small`, int8, CPU) y escribe `tools/spikes/results/tts.wav` y `tools/spikes/results/voice.json`.

**Cómo correrlo** (desde `tools/spikes/voice/`):

```
uv run --python 3.12 voice_probe.py
```

**Origen de los modelos (verificado al escribir el spike):**

| Archivo | Destino | Fuente |
| --- | --- | --- |
| Whisper `small` (CTranslate2) | `models/whisper-small/` | Hugging Face `Systran/faster-whisper-small` (`snapshot_download`) |
| `kokoro-v1.0.onnx` | `models/kokoro/` | `https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx` (tamaño 325 505 369 bytes) |
| `voices-v1.0.bin` | `models/kokoro/` | `https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin` (tamaño 28 214 398 bytes; contiene `ef_dora`) |

Paquetes: `kokoro-onnx` 0.6.1 (README del paquete: modelos v1.0), `faster-whisper` 1.2.1, `soundfile` 0.14.0.

**`av<19`:** `faster-whisper` 1.2.1 llama `av.open(..., metadata_errors=...)`, argumento que PyAV quitó en la versión 19. Las versiones 14.3 y 14.4 no tienen wheel para Windows y Python 3.12 (compilan y piden Visual Studio). Con `<19` uv resuelve 18.x, que sí tiene wheel.

**Estado:** terminado. Resultado y conclusiones en `DECISIONS.md` (D-035).

## wake/ — spike de la palabra de activación (plan 6B, D-125)

Corre los modelos de openWakeWord con `onnxruntime`, sin instalar `openwakeword`. Todo se corre desde `backend/` y usa su entorno. No se guarda audio: solo puntuaciones, en `results/wake_trial_*.json`.

| Archivo | Para qué |
| --- | --- |
| `detector.py` | El detector: bloques de 80 ms a 16 kHz, una puntuación de 0 a 1 por bloque |
| `synthetic.py` | Lo comprueba con voces de Kokoro: `uv run python ../tools/spikes/wake/synthetic.py` |
| `trial.py` | La prueba con la voz del usuario: `uv run python ../tools/spikes/wake/trial.py` y abrir `http://127.0.0.1:8770/` (`--fast` acorta las pruebas) |

Modelos en `models/wake/`, desde `https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/`. Licencia CC BY-NC-SA 4.0, solo uso no comercial.

| Archivo | Bytes | SHA-256 |
| --- | --- | --- |
| `melspectrogram.onnx` | 1 087 958 | `ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f` |
| `embedding_model.onnx` | 1 326 578 | `70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f` |
| `hey_jarvis_v0.1.onnx` | 1 271 370 | `94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb` |
