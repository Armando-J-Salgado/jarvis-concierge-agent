# tools/qa-analysis

Carpeta de trabajo de QA. El Reviewer la usa al cerrar cada fase (`.claude/agents/reviewer.md`) para correr las pruebas del alcance de esa fase y escribir su reporte. Cuando la cuota no alcanza para el Reviewer, el smoke lo hace el usuario a mano con `SMOKE_MANUAL.md`.

## Archivos clave

| Ruta | Para qué |
| --- | --- |
| `README.md` | Este archivo: cómo se usa la carpeta y la regla de cuota. |
| `SMOKE_MANUAL.md` | Guía de smoke manual por fase y perfil (staging / production). La fase 0 tiene su sección completa. |
| `REPORT_TEMPLATE.md` | Plantilla del reporte que escribe el Reviewer en `reports/`. |
| `run-integration.ps1` | Pruebas de integración de la fase (`-Phase`). Hoy es un marcador. |
| `run-e2e.ps1` | Pruebas e2e con Playwright contra el FakeBrain (`-Phase`, `-Headed`). Hoy es un marcador. |
| `reports/` | Reportes del Reviewer: `reports/<fase>-<AAAA-MM-DD>.md`. Se commitean. |
| `artifacts/` | Capturas y logs de las pruebas. Ignorada por Git; el reporte cita sus rutas. |

## Interfaz de los scripts

Ambos se ejecutan con Windows PowerShell 5.1 desde la raíz del repo:

```powershell
powershell -NoProfile -File tools/qa-analysis/run-integration.ps1 -Phase 1
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 2
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 2 -Headed
```

- `-Phase` es obligatorio, entero de 0 a 6 (fases del plan general). Un valor fuera de rango o ausente hace que PowerShell rechace la llamada con su propio mensaje y salga con código `1`; no significa que hubo fallas.
- `-Headed` (solo e2e) muestra el navegador; por defecto corre sin ventana.
- Códigos de salida previstos: `0` todo verde, `1` hay fallas, `2` entorno no listo (falta Node, uv, Python 3.12, navegadores de Playwright o dependencias del backend).

Mientras son marcadores, imprimen `no e2e tests yet (phase 2)` o `no integration tests yet (phase 1)` y salen con `0`.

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

Ambos deben imprimir su marcador y terminar con `0`.
