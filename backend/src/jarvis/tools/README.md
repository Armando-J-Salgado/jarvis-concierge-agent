# jarvis.tools

Filtro de herramientas: para cada llamada que intente el cerebro, decide en código si se permite o se rechaza y por qué (D-037, D-041 a D-043, D-049). Es determinista y no llama a ningún conector.

## Capas de `ToolFilter.decide(call, context)`

La primera capa que rechaza gana; `Decision.rule` dice cuál fue.

| # | `rule` | Qué revisa |
| --- | --- | --- |
| 1 | `global_prohibition` | La herramienta está en `prohibitions.py`. Rechazo siempre. |
| 2 | `catalog` | No está en `catalog.py` (D-041). Rechazo. |
| 3 | `context` | `exact`: solo pasa la llamada autorizada, con nombre e input idénticos (JSON canónico, D-049); después **sigue** a las capas 4 y 5. `news`: solo `WebSearch`, `WebFetch`, `ToolSearch` y `Skill`; cualquier herramienta de conector (también lecturas) se rechaza, porque en noticias se procesa contenido web no confiable. `WebSearch`/`WebFetch` solo existen en `news`. |
| 4 | `guard` | Reglas condicionales (`guards.py`). Las de "rechazo siempre" aplican también en `exact`; las de "solo en exact" pasan ahí y rechazan fuera. |
| 5 | `profile` | Lecturas pasan. Escrituras y borrados: primero se extraen los destinos (si no se pueden, rechazo en ambos perfiles). En `staging`, todos deben estar en el sandbox (D-027, D-043). En `production`, la capacidad debe estar liberada (D-028). Aplica también en `exact`: deshacer una acción pasa si sus destinos siguen en el sandbox y la capacidad sigue liberada. |
| — | `allow` | Ninguna capa rechazó. |
| — | `internal_error` | Cualquier excepción inesperada. Siempre rechaza (nunca permite). |

`reason` es una frase fija en inglés y nunca contiene valores del input (D-050, D-051).

## Archivos clave

- `model.py`: tipos (`Capability`, `Kind`, `Context`, `ToolCall`, `Target`, `Decision`, `FilterContext`).
- `names.py`: nombres completos de las herramientas que otros módulos referencian (D-033).
- `prohibitions.py`: prohibiciones globales (D-037). `PROHIBITED_TOOL_NAMES` es la lista explícita de nombres completos para `disallowed_tools` (D-031). Los prefijos de conectores completos (Docs, Sheets, Drive, Claude Docs y `notion-calendar-`) se cubren solo por prefijo.
- `catalog.py`: `ToolSpec` y `CATALOG`, la tabla declarativa de herramientas.
- `targets.py`: normalización de IDs de Notion (32 hex en minúsculas) y extractores de destino. Fallan con `TargetError`.
- `guards.py`: reglas condicionales (etiquetas de sistema, invitados, borrados, skills, columnas, eventos propios).
- `inverses.py`: llamadas inversas para deshacer (D-049). Sin ID en la respuesta, no hay inversa.
- `responses.py`: lectores tolerantes de respuestas. Devuelven `None` si no entienden la forma (falla cerrado).
- `provenance.py`: `Provenance.is_sandbox(target)` y `Provenance.observe(call, response, context)` sobre `ObservedResourcesRepository` (D-043). En `production` no registra nada.
- `filter.py`: `ToolFilter`, que une las capas.

## Formas de respuesta supuestas

Ninguna respuesta real de los conectores se ha capturado todavía. Los lectores de `responses.py` y los inputs de lectura de `targets.notion_source_id` están marcados con `# assumed shape, confirm in phase 2`. Hasta confirmarlos, una forma distinta provoca que no se registre nada (y, al no registrar, las escrituras sobre esos IDs se rechazan).

## Cómo agregar una herramienta

No se agrega sin plan o decisión previa (D-041): la herramienta, su capacidad, su tipo, cómo se extrae su destino y sus reglas tienen que estar en el plan de la fase y, si cambian reglas, en `DECISIONS.md`.

Luego:
1. Agregar la fila a `CATALOG` (o al bloque de lecturas) con su capacidad y tipo. Una escritura o un borrado necesita `targets`.
2. Si tiene reglas condicionales, escribir el guard en `guards.py`. Si su inversa es simple, usar `copy_inverse` en `inverses.py`.
3. Actualizar la tabla `EXPECTED` de `tests/test_tools_catalog.py`. El test falla si el catálogo y la tabla no coinciden.
4. Agregar el caso a la matriz de escrituras de `tests/test_tools_filter.py` si es una escritura.

Nunca agregar lógica `if nombre == ...` en `filter.py`: las reglas van en la tabla o en un guard.

## Prohibiciones (D-037)

- `permanent` (nunca se liberan): Gmail `send_message`, `reply`, `forward`, `create_draft`, `update_draft`, `delete_draft`.
- `v1`: Gmail `mark_message_spam`, `mark_thread_spam`, `delete_label`, `update_label`, `download_gmail_attachment`; Calendar `respond_to_event`; Notion de comentarios (`notion-create-comment`, `notion-update-comment`, `notion-delete-comment`, `notion-get-comments`, `notion-set-discussion-resolved`, `notion-set-comment-reaction`), memoria y skills (`notion-memory-search`, `notion-convert-page-to-skill`, `notion-download-skill`, `notion-upload-skill`, `notion-update-skill-settings`, `notion-get-enabled-skills`); prefijos `mcp__claude_ai_Google_Docs__`, `mcp__claude_ai_Google_Sheets__`, `mcp__claude_ai_Google_Drive__`, `mcp__claude_ai_Claude_Docs__`, y `notion-calendar-*`.

## Cómo probar

Desde `backend/`:

```powershell
uv run pytest tests/test_tools_targets.py tests/test_tools_responses.py tests/test_tools_guards.py tests/test_tools_inverses.py tests/test_tools_prohibitions.py tests/test_tools_catalog.py tests/test_tools_provenance.py tests/test_tools_filter.py
uv run --with pytest-cov pytest --cov=jarvis.tools   # cobertura (evidencia, no gate)
```

Los tests usan dobles en memoria; `test_tools_provenance.py` también usa SQLite real con `tmp_path`. Ninguno toca conectores, `data/` ni `config/` reales.
