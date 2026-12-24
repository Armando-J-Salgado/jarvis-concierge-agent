# tools/qa-analysis

Carpeta de trabajo de QA. El Reviewer la usa al cerrar cada fase (`.claude/agents/reviewer.md`) para correr las pruebas del alcance de esa fase y escribir su reporte. Cuando la cuota no alcanza para el Reviewer, el smoke lo hace el usuario a mano con `SMOKE_MANUAL.md`.

## Archivos clave

| Ruta | Para qué |
| --- | --- |
| `README.md` | Este archivo: cómo se usa la carpeta y la regla de cuota. |
| `SMOKE_MANUAL.md` | Guía de smoke manual por fase y perfil (staging / production). Las fases 0 y 1 tienen sus secciones completas. |
| `ws_client.py` | Cliente mínimo del servidor local (uv script): envía una orden y muestra sus eventos. Lo usa el smoke. |
| `REPORT_TEMPLATE.md` | Plantilla del reporte que escribe el Reviewer en `reports/`. |
| `run-integration.ps1` | Pruebas de integración de la fase (`-Phase`). Desde la fase 1 corre `pytest -m integration` del backend (FakeBrain). |
| `run-e2e.ps1` | Pruebas e2e con Playwright (Chromium) contra el FakeBrain (`-Phase`, `-Headed`). Fase 2: el panel de TO-DOs. Fase 3: Fechas y Noticias, y los de la fase 2 (`frontend/e2e`). Fase 4: el correo (`mail.spec.ts`: triage, pregunta y regla, deshacer, limpieza de Promotions), y todos los anteriores. Fase 5: el resumen diario (`summary.spec.ts`), y todos los anteriores. Fase 6: la esfera (`orb.spec.ts`) y la voz (`voice.spec.ts`, con micrófono falso y FakeSTT/FakeTTS), y todos los anteriores. |
| `reports/` | Reportes del Reviewer: `reports/<fase>-<AAAA-MM-DD>.md`. Se commitean. |
| `artifacts/` | Capturas y logs de las pruebas. Ignorada por Git; el reporte cita sus rutas. |

## Interfaz de los scripts

Ambos se ejecutan con Windows PowerShell 5.1 desde la raíz del repo:

```powershell
powershell -NoProfile -File tools/qa-analysis/run-integration.ps1 -Phase 1
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 2
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 3
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 6
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 3 -Headed
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 4
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 5
```

- `-Phase` es obligatorio, entero de 0 a 6 (fases del plan general). Un valor fuera de rango o ausente hace que PowerShell rechace la llamada con su propio mensaje y salga con código `1`; no significa que hubo fallas.
- `-Headed` (solo e2e) muestra el navegador; por defecto corre sin ventana.
- Códigos de salida previstos: `0` todo verde, `1` hay fallas, `2` entorno no listo (falta Node, uv, Python 3.12, navegadores de Playwright o dependencias del backend).

`run-integration.ps1` para las fases 1 a 6 corre todas las pruebas con el marcador `integration` del backend (`uv run pytest -m integration` desde `backend/`), también las de las fases anteriores: sale `0` si pasan, `1` si fallan y `2` si falta `uv` o la carpeta `backend/`. Para la fase 0 imprime `no integration tests for phase 0` y sale con `0`. `run-e2e.ps1` para las fases 2 a 5 corre `frontend/e2e` (Playwright, Chromium). Para las demás fases imprime `no e2e tests for phase <n>` y sale con `0`. Sus pasos:

1. Comprueba uv, Node, el paquete `@playwright/test` (`npm ci`) y Chromium (`npx playwright install chromium`); si falta algo, sale con `2`.
2. Reconstruye `frontend/dist` si falta o es más viejo que `frontend/src`.
3. Busca un puerto libre entre 8801 y 8810 (nunca el 8765 de un Jarvis real). Si no hay, sale con `2`.
4. Prepara una carpeta temporal con `backend/tests/seed_e2e.py` (configuración de prueba con IDs ficticios, cassettes y bases observadas). Nunca usa `data/`.
5. Arranca `uv run python -m jarvis` en `backend/` con `JARVIS_BRAIN=fake` y la carpeta temporal; espera a `/health`.
6. Corre `npx playwright test --reporter=list` con `JARVIS_E2E_BASE_URL` del puerto.
7. Detiene el árbol de procesos del backend (también si falla algo o si se cayó a mitad) y borra la carpeta temporal (token, base y logs).

Artefactos: solo capturas de las fallas, en `frontend/test-results/` (ignorada por Git). No hay trazas ni informe HTML: una traza registra las cabeceras de cada petición y ahí viaja el token (D-046).

## Prueba de integración de la fase 1

`tests/integration/test_phase1_e2e.py` (backend) arranca `create_app` con FakeBrain y cassettes en `tmp_path`. Recorre por HTTP y WebSocket una escritura permitida en el sandbox con su deshacer, y un intento de envío de correo denegado por prohibición global. Verifica el orden de los tipos de evento de cada orden y que ningún evento lleva argumentos de herramienta ni el texto de la orden. Corre también con un `uv run pytest` normal (no se excluye del CI).

## Cliente del servidor (`ws_client.py`)

Un script de uv (PEP 723). Requiere el servidor en marcha (`cd backend; uv run python -m jarvis`, con `JARVIS_BRAIN` y `JARVIS_ENV` según el caso). Desde la raíz del repo:

```powershell
uv run tools/qa-analysis/ws_client.py "<orden>" [--timeout 120] [--show-text] [--port 8765] [--data-dir <carpeta>]
```

- Lee el token de `data/session.token` (o de `<carpeta>/session.token` con `--data-dir`, para un servidor que corre en otra carpeta, como la temporal del e2e) y **nunca** lo imprime. Abre primero el WebSocket y después envía la orden con `POST /command`.
- Imprime una línea por evento de su orden y cada `quota`, hasta `done`, `error` o el tiempo de espera. Por defecto no muestra contenido: el texto solo como número de caracteres; las herramientas con `name`, `allowed`, `rule` y `reason`; la cuota en porcentajes. `--show-text` agrega el texto.
- Códigos de salida: `0` terminó con `done`; `1` terminó con `error`, se agotó el tiempo, se cerró la conexión o el servidor rechazó la orden; `2` no hay token, el servidor no responde o rechaza la sesión.
- Las funciones puras (lectura del token y formato de cada evento) se prueban con `backend/tests/test_ws_client.py`: `uv run pytest tests/test_ws_client.py` desde `backend/`.

## Regla de cuota (D-010)

Se mide sobre la ventana de 5 h en `.claude/state/quota.json`:

| Uso | Quién hace el smoke |
| --- | --- |
| Menos de 70 % | El Orchestrator lanza el Reviewer; el Reviewer corre los scripts y el smoke del alcance de la fase. |
| De 70 % a 90 % | **No se lanza el Reviewer.** El usuario sigue `SMOKE_MANUAL.md` a mano y reporta el resultado. |
| Más de 90 % | Se pausa el trabajo hasta el reinicio de la ventana (lo decide el Orchestrator con `HANDOFF.md`). |

## Perfiles de datos (D-027, D-028)

- **staging:** lecturas y escrituras, pero solo sobre el sandbox (página "Jarvis Sandbox" en Notion, calendario "Jarvis Test", etiqueta `jarvis-test` en Gmail).
- **production:** solo lecturas sobre los datos reales. Las escrituras están bloqueadas en código hasta que el usuario libera la capacidad (archivo `liberaciones`).

Las pruebas automáticas (`run-*.ps1`) corren contra el FakeBrain y nunca contra conectores reales (D-012). El smoke con conectores reales es el único que toca datos.

## Cómo probarlo

```powershell
powershell -NoProfile -File tools/qa-analysis/run-integration.ps1 -Phase 1; $LASTEXITCODE
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 2 -Headed; $LASTEXITCODE
```

La integración de la fase 1 debe terminar con `0` y las pruebas en verde. El e2e de la fase 2 todavía es marcador: imprime su mensaje y termina con `0`.
