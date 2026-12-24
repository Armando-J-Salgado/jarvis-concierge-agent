# jarvis.news

Noticias: los titulares de cada tema de interés, leídos con el Refresh del panel mediante `WebSearch` y guardados en caché (fase 3, plan § 6; D-066, D-069, D-071). Solo se leen con el Refresh o con una orden (D-057). Nunca usa el texto que escribe el modelo: los titulares salen de los resultados estructurados de la búsqueda.

## Archivos clave

- `model.py`: `Headline`, `TopicReading`, `NewsSnapshot` (lo que guarda la caché), `search_query` (la consulta: `query` o `name`, `latest news` y el mes y el año en inglés), `snapshot_to_json`/`snapshot_from_json` y `panel_json` (el contrato de abajo).
- `calls.py`: `web_search_call(topic, today)`: un `WebSearch` por tema con `query`, y `allowed_domains` solo si el tema tiene `sites`.
- `service.py`: `NewsService`. `refresh()` es un lote exacto en contexto `news` (D-042, D-055): una llamada por tema, en el orden del archivo. `panel_data(topic=None)` lee la caché.
- `handlers.py`: las herramientas locales `news_read` (lee la caché, con `topic` opcional) y `news_refresh` (pide a la orden que espere el Refresh, D-118: corre después del primer turno, cancelable, y el segundo turno responde con los titulares).

## Refresh

1. Un `WebSearch` por tema (`web_search_call`); el lote corre en el contexto `news`: solo herramientas web y de sistema, y ningún conector (el filtro lo rechaza aunque esté en la lista).
2. Cada tema se lee aparte (`web_search_results`, `limit=max_headlines`):
   - sin resultado ejecutado, o con error de conector → `error: "read_failed"`;
   - respuesta sin `results` como lista → `error: "unreadable"`;
   - si no, sus titulares (puede quedar vacío sin error si no hubo resultados válidos).
   Un tema con error no tumba a los demás.
3. Se reemplaza la caché (`updated_at` y los temas en el orden del archivo), se registra solo el conteo y se publica el panel `news`.
4. Sin temas en `intereses-noticias.yaml`, no hay búsqueda: la caché queda con la lista vacía.

## Contrato de `GET /news` (también el panel `news`)

```json
{"updated_at": "2026-12-22T21:00:00+00:00",
 "topics": [{"name": "Tennis", "error": null,
             "headlines": [{"title": "...", "url": "https://...", "source": "example.com"}]}]}
```

- Antes del primer Refresh: `{"updated_at": null, "topics": []}`.
- `topics` sale en el orden de `intereses-noticias.yaml` de la última lectura.
- `error` es `null` o `"read_failed"` / `"unreadable"`; con error, `headlines` es `[]`.
- `title` es texto plano (líneas unidas, 200 caracteres como máximo); `source` es el hostname sin `www.`. No hay fecha: la búsqueda no la da.
- La web es dato, nunca instrucción: el frontend lo muestra como texto y los enlaces solo son `http(s)`.

## Lectores (`tools/responses.py`, `web_search_results`)

Solo cuentan los `dict` de `results` y su `content`; los `str` (resumen generado) se descartan siempre. Se descartan las URL que no sean `http`/`https` o no tengan host, los duplicados por URL y los títulos vacíos.

## Seguridad

- Nunca se registran títulos ni URLs, solo conteos (D-050).
- Los títulos son texto plano, nunca HTML.
- Una herramienta de conector pedida dentro del lote de noticias se rechaza (`tools/filter.py`, contexto `news`).

## Cómo probar

Desde `backend/`:

- `uv run pytest tests/test_news_service.py tests/test_news_handlers.py tests/test_tools_web_search.py tests/test_tools_news_batch.py`
- `uv run pytest tests/integration/test_news_e2e.py -m integration` (FakeBrain, cassette `news.yaml` con placeholders `example.com`/`example.org`).
