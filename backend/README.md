# backend

El servidor de Jarvis en Python 3.12 (uv): FastAPI, el cerebro (Claude Agent SDK o CLI con la cuenta personal), el filtro de herramientas, la caché y la cola local, y la voz (faster-whisper y kokoro-onnx).

**Estado:** vacío. El esqueleto (uv, ruff, pyright, pytest) llega en la fase 0, con la feature "Esqueleto del backend"; el código real, en la fase 1.

Los skills de runtime de Jarvis vivirán en `runtime/plugin/skills/` y se cargan como plugin local, con `setting_sources=[]` (D-030).
