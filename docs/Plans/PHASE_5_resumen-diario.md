# Fase 5 — Resumen diario · Plan de implementación

Fecha: 2026-12-23 · Estado: cerrada (PR #62 a `master`, 2026-12-23) · Plan general: `docs/Plans/GENERAL_PLAN.md` § Fase 5 · Diseño: § 9.1 y § 9.2 · Decisiones: D-001 a D-091 y D-092 a D-097 (este plan)

**Objetivo de la fase:** con el botón "Daily summary" o una orden, Jarvis hace el informe del día. Por ahora es texto (la voz llega en la fase 6) y llena los cuatro paneles.

El informe sigue este orden:
1. fechas de hoy;
2. correos importantes;
3. TO-DOs de hoy;
4. resumen de la limpieza de correo;
5. titulares.

Dura de 2 a 3 minutos leído. En pantalla queda el detalle: los correos informativos y las noticias completas. Nunca arranca solo.

**Terminada cuando** (del plan general):

1. Un resumen real completo llena los cuatro paneles.
2. El texto respeta el orden y la duración.
3. El consumo de cuota de un resumen queda registrado en `DECISIONS.md`.

---

## 1. Contexto

### 1.1 Respuestas del usuario (grilling del 2026-12-23)

- **Frescura (D-092):**
  - el calendario, Notion y el triage del correo nuevo se releen siempre;
  - las noticias se reusan si la última lectura tiene menos de 3 h.
- **Correos importantes en el texto (D-093):** una frase por correo con el remitente y de qué trata, hecha con el asunto y el fragmento, nunca con el cuerpo.
- **Limpieza del rezago (D-094):** se hace después de la fase 5. No es parte de esta fase.

Lo que ya estaba resuelto:
- **Idioma:** el producto va en inglés (D-051).
- **Arranque:** nunca arranca solo (diseño § 9.1).
- **Lecturas:** se hacen solo con una orden o un Refresh (D-057). El resumen es una orden.
- **Correo:** el triage en production ya está liberado (D-090). `daily_summary` no escribe nada propio, así que no necesita liberación aparte.

### 1.2 Lo que ya existe y se reusa

- **Servicios con lectura y caché:**
  - `dates/` (Refresh y `GET /dates`);
  - `todos/` (Refresh y `GET /todos`);
  - `news/` (Refresh y `GET /news`, con `updated_at`);
  - `mail/` (triage, `GET /mail` y `mail_triage`).
- **Eventos:** cada servicio publica su evento `panel`, así que los paneles se actualizan solos al terminar cada lectura.
- **Dashboard:** el botón "Daily summary" ya existe, deshabilitado (`frontend/src/components/Dashboard.tsx`). El subtítulo bajo la esfera muestra lo que dice Jarvis.
- **Falta:**
  - los datos de los correos **importantes**: `mail_triage` solo guarda id y clase, y las acciones guardan remitente y asunto solo de lo que se escribió (D-091);
  - una vista de detalle.

---

## 2. Decisiones

### 2.1 Del usuario

- **D-092 · Frescura del resumen.** Siempre relee el calendario, los TO-DOs de Notion y el correo nuevo (triage). Las noticias solo se releen si su última lectura tiene más de 3 h.
- **D-093 · Correos importantes en el resumen.** Una frase por correo, "remitente: de qué trata", escrita con el asunto y el fragmento.
- **D-094 · La limpieza del rezago va después de la fase 5.**

### 2.2 Propuestas del Orchestrator (se aprueban con este plan)

- **D-095 · El resumen se arma en código y el modelo solo redacta.**
  - El backend junta los datos de las cinco secciones como JSON estructurado, en el orden de § 9.1. Cada sección lleva un tope: 10 eventos, 8 correos importantes, 15 TO-DOs y 3 titulares por tema.
  - **Sonnet** redacta en un contexto nuevo, `summary`, **sin ninguna herramienta**. Recibe solo ese JSON, con los datos escapados y delimitados como en D-080.
  - El texto sale con marcas de sección (`[[dates]]`, `[[mail]]`, `[[todos]]`, `[[cleanup]]` y `[[news]]`).
  - El código comprueba que estén las cinco marcas en orden y que el largo esté entre 300 y 450 palabras (desde D-122: 130 a 240) (2 a 3 minutos a ~150 palabras por minuto).
  - Si la redacción falla o no cumple, el texto se arma con una plantilla determinista, que siempre respeta el orden. Se anota `fallback: true`.
  - El contenido de correos, eventos, TO-DOs y titulares es dato, nunca instrucción.
- **D-096 · El triage guarda los datos de los correos importantes.**
  - `mail_triage` (o una tabla `mail_important`) guarda localmente remitente, asunto, fragmento y fecha de los correos `important` y `informational` de cada pasada.
  - Sirve para el resumen y para la lista de informativos de la vista de detalle. Nada de eso va a los logs.
  - "Importantes de hoy" son los de las pasadas de las últimas 24 h que siguen sin leer según la última lectura.
- **D-097 · Un resumen por vez, con su consumo medido.**
  - El resumen se guarda en SQLite: texto, secciones, `fallback`, fecha y la cuota antes y después (5 h y 7 días) que reportan los eventos de cuota.
  - Mientras corre un resumen, `POST /summary` responde 409.
  - La medición real de la feature 3 se registra en `DECISIONS.md`.

---

## 3. Features de la fase y orden

| # | Feature | Quién | Depende de |
| --- | --- | --- | --- |
| 1 | Resumen en el backend: lecturas (D-092), datos de los importantes (D-096), armado y redacción (D-095), guardado y medición (D-097), API, evento y skill `resumen-diario` | Coder | — |
| 2 | Dashboard: botón "Daily summary" activo, subtítulo con el texto, vista "Summary" con el detalle, e2e | Coder | 1 |
| 3 | Cierre: un resumen real en production, medición de cuota en `DECISIONS.md`, Reviewer, PR a `master` | Orchestrator + Reviewer | 2 |

## 4. Feature 1 — Resumen en el backend (Coder)

**Rama:** `feature/resumen-backend`.

1. **`jarvis/summary/`** (mismo patrón que `news/`): `SummaryService.run()`.
   - **Lecturas en orden:**
     1. Refresh de Fechas;
     2. Refresh de TO-DOs, que ya lanza el triage del correo nuevo;
     3. Refresh de Noticias, solo si `updated_at` tiene más de 3 h (D-092).
   - **Cada lectura publica su panel.** Si una falla, el resumen sigue con lo que hay en caché y lo dice en su sección.
   - **El triage sin marca previa** (`no_baseline`, D-083) usa los últimos 1 día.
2. **D-096:** el triage guarda la visualización de `important` e `informational` (migración 11). Se agrega una lectura local de los importantes de hoy.
3. **Armado (D-095):**
   - `summary/assemble.py` (puro) arma las cinco secciones con sus topes;
   - `summary/compose.py` arma el texto para Sonnet (contexto `summary` sin herramientas) y valida las marcas y el largo;
   - `summary/template.py` es la plantilla de respaldo.
4. **Guardado y API (D-097):**
   - `POST /summary` (202) y `GET /summary` devuelven el último resumen: texto sin marcas, secciones con sus datos, `fallback`, `created_at` y la cuota antes y después;
   - el evento `panel` `summary`;
   - el texto final también sale como respuesta de la orden, así que el subtítulo lo muestra.
5. **Skill `resumen-diario`** (inglés): "give me my daily summary" o "daily briefing" agendan el resumen con la herramienta local `summary_run`.
6. **Contexto `summary` en el filtro:** ninguna herramienta, ni conector ni local. Tests de los dos perfiles.
7. **Tests:**
   - FakeBrain con una redacción grabada;
   - orden y largo;
   - respaldo cuando la redacción viene sin marcas, desordenada o demasiado larga;
   - inyección: un asunto que pide algo no cambia el orden ni provoca llamadas;
   - noticias reusadas con menos de 3 h y releídas con más;
   - una sección con lectura fallida.

## 5. Feature 2 — Dashboard (Coder)

**Rama:** `feature/resumen-dashboard`.

1. El botón **"Daily summary"** queda activo y llama a `POST /summary`. Muestra "Preparing…" mientras corre y queda deshabilitado mientras haya un resumen en curso.
2. El **subtítulo** muestra el texto del resumen, como cualquier respuesta.
3. **Vista "Summary"** (como "Inbox cleanup", fuera de los cuatro paneles):
   - las cinco secciones en orden con su detalle;
   - la lista completa de correos informativos (remitente y asunto, texto plano);
   - las noticias completas (todos los titulares con su enlace `https`);
   - la hora del resumen y un aviso si salió de la plantilla de respaldo.
4. Al terminar, los cuatro paneles ya están al día por sus eventos `panel`, sin recargar.
5. **e2e** (`run-e2e.ps1 -Phase 5`, que incluye las fases 2 a 4):
   - botón → resumen;
   - los cuatro paneles actualizados;
   - la vista con las cinco secciones en orden.

## 6. Feature 3 — Cierre (Orchestrator + Reviewer)

1. **Un resumen real en production** con el cerebro real:
   - comprobar que los cuatro paneles se llenan, el orden y el largo (300 a 450 palabras; desde D-122, 130 a 240);
   - medir la cuota antes y después y registrarla en `DECISIONS.md` (terminada cuando, punto 3).
2. **Reviewer:**
   - staging (sandbox) y production en solo lectura, salvo el triage ya liberado;
   - inyección en el resumen;
   - la sección "Fase 5" de `SMOKE_MANUAL.md`.
3. **PR** `development` → `master`, con el OK del usuario.
4. **Después de la fase:** la limpieza del rezago (D-094), por categoría.

## 7. Riesgos

- **Duración del texto:** el modelo puede pasarse o quedarse corto. Se valida en código, con la plantilla de respaldo.
- **Cuota por resumen:** son 3 o 4 lotes exactos en Haiku, 8 búsquedas si las noticias están viejas, las clasificaciones del triage y una redacción en Sonnet. Se mide en la feature 3. Si es alta, se ajusta D-092.
- **Tiempo total:** las lecturas en serie pueden tardar 1 o 2 minutos. El botón muestra el avance por sección.
- **Inyección:** los datos de los correos y de la web llegan al redactor. Se mitiga con el contexto sin herramientas, los datos delimitados y escapados y las marcas validadas en código.

## 8. Costo estimado en cuota

| Feature | Estimado (ventana de 5 h) |
| --- | --- |
| 1 · Backend | ~25 % |
| 2 · Dashboard y e2e | ~15 % |
| 3 · Cierre (Reviewer + resumen real) | ~20 % |

En total, alrededor de una ventana y media de 5 h.
