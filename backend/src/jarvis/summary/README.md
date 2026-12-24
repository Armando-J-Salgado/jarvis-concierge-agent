# jarvis.summary

El resumen diario (fase 5, plan § 4 · D-092 a D-097). Con una orden o con `POST /summary`, Jarvis relee lo que corresponde, llena los cuatro paneles, arma cinco secciones en orden fijo y pide a Sonnet un texto de unas 185 palabras (válido de 130 a 240, D-122), en inglés, que agrupa, cuenta y prioriza en lugar de leer campo por campo. Si la redacción no cumple, sale una plantilla determinista. El resultado se guarda con la cuota antes y después.

## Flujo de un resumen (`SummaryService.run()`)

1. **Lecturas, en serie** (D-092). Cada una publica su propio panel.
   1. Refresh de Fechas (`DatesService.refresh()`). Siempre. Antes publica `status acting` con `step: "calendar"`.
   2. Refresh de TO-DOs (`TodosService.refresh()`). Siempre, con `step: "todos"`. Después, si `mail` está liberado en el perfil, la pasada de correo (`MailTriageService.refresh()`), con `step: "mail"`. Si responde `no_baseline`, otra pasada con `days=1` (D-083).
   3. Refresh de Noticias (`NewsService.refresh()`), solo si `updated_at` es nulo o tiene más de 3 h; entonces publica `step: "news"`. Con la caché reciente no hay paso de noticias.
   Una lectura que falla no corta el resumen: su sección usa la caché y queda `stale` con el motivo.
   El paso se informa con `progress(step)` (inyectado en `app.py`, que publica el `status acting` de la orden o del trabajo en curso). El servicio no conoce la cola (D-121).
2. **Armado** (`assemble.py`, puro). Cinco secciones (más la lista `informational`, D-096, hasta 50) en el orden fijo `dates`, `mail`, `todos`, `cleanup`, `news`, con sus topes: 10 eventos de hoy, 8 correos importantes de las últimas 24 h, 15 TO-DOs de hoy y atrasados (con su fecha y sus días de atraso, para que el modelo no los deduzca del nombre), los conteos del último triage y las preguntas pendientes, y 3 titulares por tema.
3. **Redacción** (`compose.py`). Antes publica `step: "writing"`. Una petición `BrainRequest(context=SUMMARY, model="sonnet")` sin herramientas. Los datos van como JSON escapado (`<`, `>`, `&` como `\u003c` y similares) entre `<data>` y `</data>`. La instrucción pide el estilo de D-122: agrupar, contar, decir lo que comparten los elementos, lo más importante primero, frases cortas, y nunca una causa o un juicio que los datos no sostengan. La respuesta debe traer las cinco marcas `[[dates]]`, `[[mail]]`, `[[todos]]`, `[[cleanup]]` y `[[news]]` una sola vez y en ese orden, sin texto antes de la primera, y entre 130 y 240 palabras fuera de las marcas.
   - Si no cumple: **un** reintento con la instrucción "Rewrite to fit".
   - Si el reintento tampoco cumple: `template.py`, determinista, en inglés, en el mismo orden y con las cinco secciones siempre (límite de 240 palabras). Para caber, lista menos elementos por sección ("And N more.") y nunca quita una sección. Queda `fallback: true`.
4. **Guardado** (`store.py`, tabla `summaries`, migración 11). El texto sale sin marcas. Se guardan las secciones, las marcas `stale`, la cuota antes y después (`five_hour_pct`, `seven_day_pct` del último evento de cuota). El texto final va al subtítulo como evento `text` de la orden en curso.
5. **Panel** `summary` con el mismo cuerpo que `GET /summary`, al empezar (`running`) y al terminar.

Si algo lanza una excepción, el resumen queda `failed` con el motivo `error`, el subtítulo dice que no se pudo terminar y el slot se libera. Un resumen `running` que deja un proceso muerto pasa a `failed` (motivo `restart`) al arrancar. Nunca queda `running`.

## Archivos clave

- `assemble.py`: `assemble(...)` y `mark_stale(...)`. Sin I/O, sin reloj: la fecha de hoy entra por parámetro (en la zona del calendario principal).
- `compose.py`: `INSTRUCTION` (en inglés), `build_prompt`, `parse` (marcas), `word_count`, `accepted_body`, `compose(sections, write)` (reintento y respaldo) y `brain_writer(brain)` (la petición en el contexto `summary`).
- `template.py`: la plantilla de respaldo (`render`, `word_count`, `ITEM_LIMITS`).
- `store.py`: `SummaryStore` (`start`, `finish`, `fail`, `recover_interrupted`, `latest`).
- `service.py`: `SummaryService` (`claim`, `release`, `run_claimed`, `run`, `latest`, `recover_interrupted`, y el `progress` por paso de D-121).
- `handlers.py`: `summary_handlers`, la herramienta local `summary_run` (agenda el resumen después de la orden; responde corto; si ya hay uno, responde que está en curso).
- Datos de los correos importantes: `mail/seen.py` (`SeenStore`, D-096).

## Contrato de `GET /summary` (también el cuerpo del panel `summary`)

```json
{"id": 3,
 "created_at": "2026-12-23T12:00:00+00:00",
 "status": "done",
 "text": "Good morning. ...",
 "sections": {
   "dates":   {"items": [{"time": "10:00", "title": "Standup", "meet": true}], "total": 1, "stale": false, "stale_reason": null},
   "mail":    {"items": [{"sender": "Bank", "subject": "...", "snippet": "..."}], "total": 1, "stale": true, "stale_reason": "failed"},
   "todos":   {"items": [{"name": "...", "project": "Work", "status": "pending"}], "total": 1, "stale": false, "stale_reason": null},
   "cleanup": {"read": 2, "trashed": 1, "labeled": 0, "doubtful": 3, "questions": 1, "stale": false, "stale_reason": null},
   "news":    {"topics": [{"name": "Tennis", "error": null, "headlines": [{"title": "...", "url": "https://example.com/...", "source": "example.com"}]}], "stale": false, "stale_reason": null}},
 "fallback": false,
 "quota_before": {"five_hour_pct": 16.0, "seven_day_pct": 4.0},
 "quota_after": {"five_hour_pct": 18.5, "seven_day_pct": 4.1},
 "informational": [{"sender": "Shop", "subject": "...", "date": "2026-12-23T09:30:00+00:00"}],
 "stale_sections": [{"section": "mail", "reason": "failed"}],
 "reason": null}
```

- Antes del primer resumen: `{"id": null, "status": "none", ...}` con los demás campos en `null` o `[]`.
- `status`: `running` (en curso), `done` o `failed` (con `reason`).
- `sections` sale en el orden fijo. `stale_sections` lista solo las secciones con lectura fallida, con su motivo (`read_failed`, `unreadable`, `failed`, `error`, o el de Fechas).
- `informational`: el correo informativo de hoy (D-096), hasta 50 entradas, con remitente, asunto y fecha. Es solo para mostrar: nunca va al modelo.
- `news.headlines[].url`: el enlace del titular, solo para la vista de detalle. El modelo recibe título y fuente, nunca el enlace (los datos que van a Sonnet se arman sin `url`).
- Los textos de correos, eventos, TO-DOs y titulares son texto plano: el cliente los muestra como texto, nunca como HTML. Solo los enlaces de titulares se abren, y solo si son http(s).

## Reglas de seguridad

- La redacción corre en el contexto `summary`: el filtro rechaza toda herramienta (conector, web, local y `ToolSearch`) en los dos perfiles (`tools/filter.py`, D-095).
- El contenido de correos, eventos, TO-DOs y titulares es dato: va delimitado y escapado, y el código valida las marcas y el largo. Un asunto que pide una acción no cambia el orden ni provoca llamadas (prueba de inyección del e2e).
- Nada de eso va a los logs: solo conteos, motivos y códigos (D-050).

## Límites conocidos

- La plantilla de respaldo es corta por diseño (hasta 240 palabras): en un día lleno lista pocos elementos y dice cuántos quedan fuera. En un día casi vacío puede quedarse corta. Es la misma respuesta honesta que una sección vacía.
- Un correo que el usuario lee en Gmail (no Jarvis) sigue contando como importante hasta que una pasada lo vea leído (D-096).
- El SDK no quita las herramientas de la petición del resumen (`tools` de las opciones): el filtro las rechaza todas, que es la defensa de D-095.

## Cómo probar

Desde `backend/`:

```powershell
uv run pytest tests/test_summary_assemble.py tests/test_summary_compose.py tests/test_summary_service.py tests/test_summary_handlers.py tests/test_tools_summary_context.py tests/test_mail_seen.py
uv run pytest tests/test_brain_sdk.py -k "wording"
uv run pytest -m integration tests/integration/test_summary_e2e.py
```

- Todo corre con el FakeBrain y cassettes en `tmp_path` (`tests/support_api.py`). Ningún test toca Gmail, Calendar, Notion ni la web.
- El e2e usa `summary.yaml` con `match: {regex: "You write the daily briefing"}` y un texto grabado de 185 palabras; el de respaldo, otro con la sección `cleanup` quitada. El e2e también comprueba los pasos `calendar`, `todos`, `mail`, `news` y `writing` en orden.
- Con el servidor arrancado (`uv run python -m jarvis`): `POST /summary` con el token y luego `GET /summary`. Con el FakeBrain por defecto, la redacción es la del cassette de la carpeta `JARVIS_CASSETTE_DIR`.
