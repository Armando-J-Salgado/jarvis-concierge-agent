# jarvis.config

Esquemas pydantic y cargador de los archivos YAML de cada perfil (D-040).

## Archivos clave

- `schemas.py`: un modelo por archivo (`NotionSources` v2 con `root_page_id`, `projects` (con `todos_property`, plan § 7) y `todos`, D-054; `MailRules`, `NewsInterests` (`topics` con `name`, `query` opcional —si falta, la búsqueda usa `name`—, `sites` opcional que pasa a `allowed_domains`, y `max_headlines` entre 3 y 5, 3 por defecto; plan phase 3, § 6 step 1), `Releases`, `Sandbox`, `CalendarConfig` (`calendario.yaml`, D-065: `exclude`, ids o nombres exactos de calendarios que Fechas no lee)). Inmutables y con `extra="forbid"`. Las liberaciones exigen `date` y `decision` (`D-NNN`).
- `loader.py`: `load_profile_config(config_dir, env) -> ProfileConfig`. Archivo ausente → valor vacío; YAML inválido o que no cumple el esquema → `ConfigError` con ruta y campo. `sandbox` solo en staging. `calendar` (`calendario.yaml`) ausente → sin exclusiones. Usa `yaml.safe_load`.

## Cómo probar

Desde `backend/`: `uv run pytest tests/test_config_schemas.py tests/test_config_loader.py tests/test_config_examples.py`.

Los archivos de ejemplo están en `config/examples/` (raíz del repo). Ver `config/README.md`.
