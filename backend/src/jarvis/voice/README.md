# jarvis.voice

La voz de Jarvis, local y sin PyTorch (D-035): oír con faster-whisper (`small`, int8, CPU) y hablar con kokoro-onnx (`am_liam`, inglés, D-051). Los modelos se cargan una vez, en segundo plano, al arrancar el servidor. Nada de esto guarda audio en disco ni escribe texto o audio en los logs.

**Estado:** completo en la fase 6, y la palabra de activación de la fase 6B (solo el servidor: `wake.py`, `endpoint.py`, `listening.py`, `wake_service.py`; el dashboard llega en el paso 3). Están los motores, el servicio con estados, la API (`/voice`, `/voice/transcribe`, `/voice/speak`) y `voz.yaml`. El micrófono, la reproducción y la esfera están en el frontend (`frontend/src/voice/` y `frontend/src/components/`).

## Archivos clave

- `engines.py`: los contratos `SpeechToText.transcribe(pcm16k) -> str` y `TextToSpeech.synthesize(text) -> (samples, rate)`, los envoltorios `WhisperSTT` y `KokoroTTS` (reciben el modelo ya construido, así las pruebas les dan un falso) y los motores falsos `FakeSTT` (siempre devuelve `FAKE_TRANSCRIPT`) y `FakeTTS` (silencio de 24 kHz, de duración proporcional al texto).
- `audio.py`: `decode_wav(bytes) -> float32 mono 16 kHz` y `encode_wav(samples, rate) -> bytes` (PCM16 en memoria con `soundfile`). Acepta PCM16 mono o estéreo de 8 a 48 kHz, máx. 30 s; remuestrea con numpy. Errores: `InvalidAudioError` y `AudioTooLongError`.
- `factory.py` (memoria, D-123): apaga MKL en CTranslate2 (`CT2_USE_MKL=0`, salvo que ya esté definida) y corre Kokoro con una sesión que devuelve la memoria de cada frase (`LeanSession`).
- `service.py`: `VoiceService`. Carga en segundo plano (`start()`), estado `loading | ready | unavailable` con un motivo corto fijo (`models_missing`, `load_failed`), un candado por motor (`asyncio.Lock`) y la ejecución en `asyncio.to_thread`. `wait_loaded()` espera el fin de la carga (pruebas y arranque). Lanza `VoiceNotReadyError` con el estado si se pide un motor antes de tiempo.
- `wake.py` (fase 6B, D-125): el contrato `WakeDetector` (`score(block) -> float` sobre bloques de 1280 muestras int16, y `reset()`), `OpenWakeWordDetector` (los tres modelos de openWakeWord v0.5.1 corridos con `onnxruntime`, un hilo y sin espera activa; las constantes son las del spike `tools/spikes/wake`), `FakeWakeDetector` (1.0 en un bloque con pico ≥ 0.5 tras uno más bajo), `WakeSessions` y `WakeEngines`.
- `endpoint.py` (fase 6B): el contrato `SpeechDetector` (`is_speech(frame)` sobre tramas de 512 muestras), `SileroSpeechDetector` (Silero VAD, el modelo que trae `faster-whisper`), `FakeSpeechDetector` (voz si RMS ≥ 0.01), `VoiceFrames` (corta los bloques en tramas enteras) y `SpeechEndpoint` (inicio y fin del habla, contados en muestras).
- `listening.py` (fase 6B): `Listener`, la máquina de estados pura (`waiting` y `listening`): recibe bloques y devuelve `ListenEvent` (`wake`, `speech_start`, `speech_end`, `no_speech`). Sin red ni reloj. En el seguimiento (`listen()`) también busca la frase.
- `wake_service.py` (fase 6B): `WakeService`, la carga en segundo plano de la palabra (`loading | ready | unavailable`, motivos `models_missing` y `load_failed`), los oyentes por sesión y la ranura de una sola escucha (una nueva toma la ranura y la vieja recibe `4001`).
- `factory.py`: `make_loader(settings, config)`. Para la palabra, `make_wake_loader(settings, config.wake)` y `real_wake_loader`: comprueban `models/wake/` (y el Silero de `faster-whisper`) antes de cargar nada, y nombran el archivo que falta. `silero_model_path` localiza el paquete sin importarlo: la voz lo importa a la vez en otro hilo, y las dos importaciones podían trabarse y dejar a Jarvis sin voz hasta reiniciar. Con `JARVIS_VOICE=fake`, los motores falsos. Con `real`, `real_loader(models_dir, config)`: comprueba que existan `whisper-small/model.bin` (o `whisper-small-en/` si `stt_model: small.en`), `kokoro/kokoro-v1.0.onnx` y `kokoro/voices-v1.0.bin` **antes** de importar los paquetes, y así una carpeta vacía no cuesta nada y dice `models_missing`.

La API vive en `jarvis/api/voice_routes.py` (ver `api/README.md`). La configuración en `jarvis/config/schemas.py` (`VoiceConfig`) y `config/examples/voz.yaml`.

## Contrato de la API

| Ruta | Qué hace |
| --- | --- |
| `GET /voice` | `{status, reason, voice, speed}`. Nunca carga nada |
| `POST /voice/transcribe` (`audio/wav`) | WAV → `{text}`. Máx. 1 MiB (se lee en streaming con tope), 30 s |
| `POST /voice/speak` `{text}` | texto → `audio/wav` (PCM16, 24 kHz). Texto de 1 a 600 caracteres, sin caracteres de control (`Cc`) ni sustitutos sueltos (`Cs`). Un cuerpo que no es `{text}`, o un JSON demasiado anidado, también es `400 invalid_text` |

Errores (cuerpo fijo, nunca el contenido enviado): `413 {"detail": {"code": "audio_too_large"}}`, `400 {"detail": {"code": "invalid_audio"}}`, `400 {"detail": {"code": "invalid_text"}}`, `503 {"detail": {"code": "voice_not_ready", "status": "loading" | "unavailable"}}`, `500 {"detail": {"code": "voice_error"}}` (el servidor sigue; el siguiente pedido funciona). Todas piden el token (`401` sin él).

## Estados

- `loading`: los modelos se están cargando (unos 5 s en esta PC). Las rutas de voz responden `503` con `status: loading`.
- `ready`: todo listo.
- `unavailable`: no se pudo cargar. `reason: models_missing` (falta un archivo de `models/`) o `load_failed` (error al cargar; el detalle va solo al log, como el nombre de la excepción). El servidor arranca igual y el resto de la API funciona. Las rutas de voz responden `503` con `status: unavailable`.

## Configuración

- `JARVIS_VOICE=fake|real` (por defecto `real`). Los tests y el e2e corren con `fake` (lo fija `backend/tests/conftest.py`).
- `JARVIS_MODELS_DIR` (por defecto `<repo>/models`).
- `voz.yaml` por perfil, con valores por defecto si falta el archivo: `voice: am_liam`, `speed: 0.9` (0.5 a 2.0, D-120), `lang: en-us`, `stt_model: small` (o `small.en`), `stt_language: en`.
- Sección `wake` de `voz.yaml` (fase 6B): `model: hey_jarvis_v0.1` (nombre de `models/wake/<nombre>.onnx`, sin rutas), `threshold: 0.8` (0.1 a 0.99), `silence_ms: 1500` (500 a 5000), `follow_up_ms: 6000` (0 a 15000; 0 deja la ventana de 6 s tras una frase). Todo con valores por defecto si falta.
- Licencia de los modelos de la palabra: CC BY-NC-SA 4.0 (openWakeWord), solo uso no comercial; no se suben al repo. Se bajan con `scripts/download_wake_models.py`.

## Cómo probar

Desde `backend/` (todo con motores falsos):

```powershell
uv run pytest tests/test_voice_audio.py tests/test_voice_engines.py tests/test_voice_service.py tests/test_voice_factory.py tests/test_api_voice.py tests/test_config_voice.py
uv run pytest -m integration tests/integration/test_voice_e2e.py
```

Prueba real con los modelos (manual, no va en CI, no descarga nada):

```powershell
uv run python scripts/voice_eval.py                        # WER aproximado y latencia de cada frase
uv run python scripts/voice_eval.py --download-small-en    # baja small.en a models/whisper-small-en/ y lo evalúa
```

Imprime, por frase, la duración del audio, el tiempo de síntesis y, por cada modelo de Whisper, el WER y la latencia; al final, las medias. Sale con código 2 si faltan los modelos de `small` y Kokoro.

## Palabra de activación (fase 6B, D-125, D-126)

El servidor oye el audio que manda la página por `WS /voice/listen` (ver `api/README.md`). Los tiempos se cuentan en muestras: 240 ms para empezar, `silence_ms` para terminar, 30 s de tope, 320 ms ignorados tras la frase y 2 s sin volver a detectar. La compuerta de voz (Silero) evita correr el detector en silencio: `scripts/wake_eval.py` mide que la detección no cambia con la compuerta y que el silencio cuesta menos del 5 % de un núcleo.

Pruebas con motores falsos: `uv run pytest tests/test_voice_listening.py tests/test_voice_endpoint.py tests/test_voice_wake.py tests/test_voice_wake_service.py tests/test_voice_wake_factory.py tests/test_config_voice.py`. Con los modelos reales, si están en `models/wake/`, el test del detector se ejecuta y, si no, se omite.
