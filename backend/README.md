# backend

El servidor de Jarvis en Python 3.12 (uv): FastAPI, el cerebro (Claude Agent SDK o CLI con la cuenta personal), el filtro de herramientas, la caché y la cola local, y la voz (faster-whisper y kokoro-onnx).

**Estado:** features 1 a 3 de la fase 1. Están la configuración por entorno, los YAML validados por perfil, el logging sin contenido, el almacén SQLite, el filtro de herramientas (`tools/`), el cerebro (`brain/`: `FakeBrain` y `SdkBrain`, con sesión y cuota) y las acciones (`actions/`: registro de lo ejecutado, deshacer, propuestas y aceptar). Todavía no hay API ni bus de eventos (feature 5).

Los skills de runtime de Jarvis vivirán en `runtime/plugin/skills/` y se cargan como plugin local, con `setting_sources=[]` (D-030).

## Archivos clave

- `pyproject.toml`: metadatos del paquete (`requires-python >=3.12,<3.13`), dependencias de runtime (`claude-agent-sdk` fijado en `uv.lock`, `pydantic`, `pydantic-settings`, `pyyaml`), grupo `dev` (pytest, pytest-asyncio, ruff, pyright, `types-PyYAML`) y configuración de ruff, pyright y pytest (`asyncio_mode = "auto"`).
- `.python-version`: `3.12`. El Python 3.14 global no se usa (D-004).
- `uv.lock`: versiones fijadas de todas las dependencias.
- `src/jarvis/settings.py`: `Settings` (variables `JARVIS_*`), `load_settings()` y `ConfigError`. Aborta si `ANTHROPIC_API_KEY` está definida o, con `JARVIS_BRAIN=sdk`, si falta la carpeta de la cuenta personal.
- `src/jarvis/config/`: esquemas pydantic (`schemas.py`) y cargador de los cinco YAML por perfil (`loader.py`). Ver `config/README.md` en la raíz.
- `src/jarvis/logging_setup.py`: JSON lines en `data/logs/jarvis.log` con rotación por tamaño (5 MB, 5 copias). `log_tool_event` registra solo identificadores y la decisión (D-050).
- `src/jarvis/voice/`: la voz (fase 6): `engines.py` (contratos y motores falsos), `audio.py` (WAV), `service.py` (carga en segundo plano, estados y candados), `factory.py` (modelos reales o falsos). Ver `voice/README.md`.
- `src/jarvis/store/`: SQLite en `data/jarvis.db` (`db.py`, `migrations.py`, `repositories.py`).
- `src/jarvis/tools/`: filtro de herramientas (D-037, D-041 a D-043, D-049): catálogo, prohibiciones, destinos, guards, inversas, procedencia de staging y `ToolFilter.decide`. Ver `tools/README.md`.
- `src/jarvis/actions/`: acciones con deshacer y propuestas (D-049). `registry.py` (`ActionsRegistry`, síncrono: registra lo ejecutado, `is_jarvis_event`, propuestas y transiciones) y `service.py` (`ActionsService`, asíncrono: `undo`, `accept`, `reject`, `expire_stale`, con un lock y `publish`). Ver `src/jarvis/actions/README.md`.
- `src/jarvis/__init__.py`: paquete `jarvis`, con `__version__ = "0.0.1"`.
- `src/jarvis/brain/`: el cerebro (D-029). `base.py` (contrato y eventos), `hooks.py` (filtro y procedencia compartidos), `fake.py` (`FakeBrain` con cassettes), `sdk.py` (`SdkBrain` sobre `ClaudeSDKClient`), `session.py` (reinicio por inactividad, D-039) y `quota.py`. Ver `src/jarvis/brain/README.md`.
- `runtime/`: lo que carga el SDK. `SYSTEM.md` (marcador hasta la feature 6, D-047) y `plugin/.claude-plugin/plugin.json` (plugin local sin skills todavía, D-030).
- `scripts/brain_smoke.py`: smoke manual del cerebro con la cuenta personal. No corre en CI. Ver `scripts/README.md`.
- `tests/`: pruebas con `tmp_path` y `monkeypatch`. Nunca tocan `data/`, `config/` real ni la cuenta personal.

## Variables de entorno

Todas empiezan con `JARVIS_`. Sin variables, Jarvis arranca en staging con el cerebro falso.

| Variable | Valor por defecto | Qué hace |
| --- | --- | --- |
| `JARVIS_ENV` | `staging` | Perfil: `staging` o `production` (D-027). |
| `JARVIS_BRAIN` | `fake` | Cerebro: `fake` (pruebas) o `sdk` (cuenta personal). |
| `JARVIS_HOST` | `127.0.0.1` | Solo `127.0.0.1` o `localhost`; otro valor se rechaza (D-046). |
| `JARVIS_PORT` | `8765` | Puerto del servidor local. |
| `JARVIS_DATA_DIR` | `<repo>/data` | Base, logs y token. Ignorada por Git. |
| `JARVIS_CONFIG_DIR` | `<repo>/config` | Carpeta de los perfiles (`staging/`, `production/`). |
| `JARVIS_SESSION_IDLE_MINUTES` | `30` | Minutos sin órdenes antes de reiniciar la sesión (D-039). |
| `CLAUDE_CONFIG_DIR` | `%USERPROFILE%\.claude-personal` | Carpeta de la cuenta personal, usada si `JARVIS_BRAIN=sdk`. |
| `JARVIS_VOICE` | `real` | Motores de voz: `real` carga los modelos de `models/`; `fake` usa los motores de prueba (tests y e2e). |
| `JARVIS_MODELS_DIR` | `<repo>/models` | Carpeta de los modelos de voz (Whisper y Kokoro, D-025). Ignorada por Git. |

`ANTHROPIC_API_KEY` **no debe estar definida**: Jarvis usa la suscripción de la cuenta personal.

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

Pruebas por módulo:

```powershell
uv run pytest tests/test_settings.py tests/test_config_loader.py   # configuración
uv run pytest tests/test_actions_registry.py tests/test_actions_service.py   # acciones: registro, deshacer, aceptar (FakeBrain)
uv run pytest tests/test_config_examples.py                         # plantillas de config/examples
uv run pytest tests/test_logging_setup.py                           # logs sin contenido
uv run pytest tests/test_store.py                                   # SQLite y migraciones
uv run pytest -m integration                                        # fase 1 de punta a punta: servidor real con FakeBrain (tests/integration)
uv run pytest tests/test_ws_client.py                                # cliente de smoke tools/qa-analysis/ws_client.py
uv run pytest tests/test_tools_*.py                                # filtro de herramientas (sin conectores reales)
uv run pytest -k brain                                             # cerebro: FakeBrain, SdkBrain con cliente simulado, cuota (sin cuenta)
uv run python scripts/brain_smoke.py                                  # smoke manual del cerebro con la cuenta personal (no es CI)
uv run python scripts/voice_eval.py                                   # WER y latencia de la voz con los modelos de models/ (manual, no es CI)
uv run --with pytest-cov pytest --cov=jarvis.tools                   # cobertura del filtro (evidencia)
```

`.venv/` no se commitea (cubierto por el `.gitignore` de la raíz).
