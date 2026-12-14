# backend

El servidor de Jarvis en Python 3.12 (uv): FastAPI, el cerebro (Claude Agent SDK o CLI con la cuenta personal), el filtro de herramientas, la caché y la cola local, y la voz (faster-whisper y kokoro-onnx).

**Estado:** esqueleto. El proyecto ya tiene uv, ruff, pyright y pytest configurados, y el paquete `jarvis` con su versión (`0.0.1`). El código real (FastAPI, cerebro, voz) llega en la fase 1.

Los skills de runtime de Jarvis vivirán en `runtime/plugin/skills/` y se cargan como plugin local, con `setting_sources=[]` (D-030).

## Archivos clave

- `pyproject.toml`: metadatos del paquete (`requires-python >=3.12,<3.13`), sin dependencias de runtime, grupo `dev` (pytest, ruff, pyright) y configuración de ruff, pyright y pytest.
- `.python-version`: `3.12`. El Python 3.14 global no se usa (D-004).
- `uv.lock`: versiones fijadas de las dependencias de desarrollo.
- `src/jarvis/__init__.py`: paquete `jarvis`, con `__version__ = "0.0.1"`.
- `tests/test_package.py`: comprueba la cadena de versión (`__version__` y metadatos instalados).

## Cómo trabajar

Desde `backend/` (PowerShell):

```powershell
uv sync                  # crea .venv con Python 3.12 e instala jarvis en modo editable
uv run ruff check        # lint
uv run ruff format --check
uv run pyright           # tipado
uv run pytest            # tests
uv run python -c "import jarvis; print(jarvis.__version__)"   # imprime 0.0.1
```

`.venv/` no se commitea (cubierto por el `.gitignore` de la raíz).
