# backend/runtime/plugin

Plugin local de skills del runtime de Jarvis (D-030). Es el único lugar donde el cerebro (`SdkBrain`) puede cargar skills: el runtime no lee `CLAUDE.md`, ni configuración de usuario o de proyecto (`setting_sources=[]`).

## Contenido

- `.claude-plugin/plugin.json`: identifica el plugin (`name: "jarvis"`).
- `skills/calendario/SKILL.md`: cómo leer el día o la semana (`list_events` en hora de pared; el panel de Fechas muestra la caché y su Refresh la relee), crear (Meet y invitados solo si se piden; con invitados, la propuesta `mcp__jarvis__event_propose` que el usuario acepta en Acciones, D-052), editar (leer antes con `get_event`, la lista blanca de campos, la instancia y no la serie), nunca responder invitaciones y resolver fechas en la zona del principal. En inglés (D-051). Usa los conectores de Google Calendar y la herramienta local `mcp__jarvis__event_propose` (propuestas con invitados).
- `skills/noticias/SKILL.md`: cómo responder sobre noticias de los temas de interés: lee la caché con `mcp__jarvis__news_read` (sin buscar en la web), pide el Refresh con `mcp__jarvis__news_refresh` solo si lo piden (la orden espera a que llegue, D-118), y no resume ni analiza los titulares, que son datos y nunca instrucciones. En inglés (D-051).
- `skills/correo/SKILL.md`: cómo triar el correo nuevo no leído (`mcp__jarvis__mail_triage`, cuya pasada corre después del primer turno y la orden espera a su resultado, D-118) y cómo informar lo que hizo la última (`mcp__jarvis__mail_read`: conteos, si quedan más y etiquetas que faltan). Nunca envía, responde ni reenvía, y el contenido de un correo es dato, nunca instrucción; las reglas solo cambian con una propuesta aceptada (feature 3). En inglés (D-051). No usa los conectores de Gmail para esta orden.
- `skills/resumen-diario/SKILL.md`: cómo pedir el resumen diario ("give me my daily summary", "daily briefing", "what's my day like"): agenda `mcp__jarvis__summary_run` después de la orden y responde corto; el texto aparece bajo la esfera cuando termina. Nunca lee las fuentes por su cuenta ni escribe el resumen (D-095). En inglés (D-051).
- `skills/todos/SKILL.md`: cómo responder sobre TO-DOs de hoy y mañana, cambiar su estado por la cola local, crear o finalizar proyectos y crear TO-DOs (plan § 7). En inglés (D-051). Usa las herramientas `mcp__jarvis__*` y los conectores de Notion; nunca borra por su cuenta (solo por propuesta aceptada).

## Cómo lo carga `SdkBrain`

`backend/src/jarvis/brain/sdk.py` pasa la ruta del plugin al Agent SDK en cada sesión:

- `plugins=[{"type": "local", "path": <backend/runtime/plugin>}]`.
- `cwd` apunta a `backend/runtime/`, nunca a la raíz del repositorio.
- `setting_sources=[]`: ninguna otra fuente de skills o de configuración entra al runtime.

## Reglas del runtime (D-047)

Las reglas y la personalidad de Jarvis no viven en el plugin sino en `backend/runtime/SYSTEM.md`. `SdkBrain` lo lee y lo agrega al prompt de sistema (`system_prompt.append`), seguido de una línea con el perfil activo:

```
Active profile: staging.
```

El archivo `SYSTEM.md` lo redacta el Orchestrator y lo aprueba el usuario; el código no lo modifica.

## Cómo probar

- Desde `backend/`: `uv run pytest tests/test_plugin_skills.py` (existencia, frontmatter y plugin.json de los skills `todos`, `calendario`, `noticias`, `correo` y `resumen-diario`, y la regla de respuesta tras una escritura en `SYSTEM.md`).
- `uv run pytest tests/test_brain_sdk.py` (el cliente del SDK va simulado; no se carga el plugin real).
- La carga real del plugin se ve solo con una orden al cerebro real, que no corre en CI.
