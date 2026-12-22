# jarvis.config

Esquemas pydantic y cargador de los archivos YAML de cada perfil (D-040).

## Archivos clave

- `schemas.py`: un modelo por archivo (`NotionSources` v2 con `root_page_id`, `projects` (con `todos_property`, plan § 7) y `todos`, D-054; `MailRules`, `NewsInterests` (`topics` con `name`, `query` opcional —si falta, la búsqueda usa `name`—, `sites` opcional que pasa a `allowed_domains`, y `max_headlines` entre 3 y 5, 3 por defecto; plan phase 3, § 6 step 1), `Releases`, `Sandbox`, `CalendarConfig` (`calendario.yaml`, D-065: `exclude`, ids o nombres exactos de calendarios que Fechas no lee)). Inmutables y con `extra="forbid"`. Las liberaciones exigen `date` y `decision` (`D-NNN`).
- `loader.py`: `load_profile_config(config_dir, env) -> ProfileConfig`. Archivo ausente → valor vacío; YAML inválido o que no cumple el esquema → `ConfigError` con ruta y campo. `sandbox` solo en staging. `calendar` (`calendario.yaml`) ausente → sin exclusiones. Usa `yaml.safe_load`.

- `rules_writer.py` (D-087): inserta una regla aceptada en `reglas-correo.yaml` sin reescribir el archivo. `insert_rule(text, list, rule)` agrega líneas al final de la lista (convierte `key: []` a bloque, conserva comentarios, BOM y fin de línea); los valores van como cadenas JSON, que YAML lee como comillas dobles, así que un `"`, `:`, `#` o salto de línea no agrega claves. `apply_rule_change(path, env, list, rule)` valida con el esquema (y el prefijo `jarvis-test` en production) antes de reemplazar el archivo con un temporal y `os.replace`; devuelve lo que el deshacer necesita. `restore_rule_file(...)` restaura los bytes exactos, o se niega con `file_changed` si el archivo ya no tiene lo que escribió Jarvis. Los errores llevan un código (`structure`, `invalid_rules`, `file_changed`, `write_failed`), nunca el contenido.
- `load_mail_rules(config_dir, env)` (en `loader.py`): solo las reglas de correo, releídas después de un cambio aceptado (D-087).

## Cómo probar

Desde `backend/`: `uv run pytest tests/test_config_schemas.py tests/test_config_loader.py tests/test_config_examples.py`.

Los archivos de ejemplo están en `config/examples/` (raíz del repo). Ver `config/README.md`.

Reglas de correo que escribe Jarvis: `uv run pytest tests/test_config_rules_writer.py tests/test_mail_rule_proposals.py tests/test_api_questions.py`.
