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
