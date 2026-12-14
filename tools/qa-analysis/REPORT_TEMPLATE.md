# Reporte de QA — Fase <n>: <nombre de la fase>

> Plantilla del Reviewer (o del usuario, si corre el smoke manual). Copiar a `reports/fase-<n>_<AAAA-MM-DD>.md` y llenar. Las fallas se documentan y se diagnostican, **no se corrigen** aquí: las corrige el Coder en un ciclo nuevo.
> No pegar contenido de correos, eventos ni páginas de Notion: solo identificadores o descripciones genéricas.

## 1. Resumen

| Campo | Valor |
| --- | --- |
| Fase | <n> — <nombre> |
| Rama @ commit | `development` @ `<hash>` |
| Alcance | <capacidades de la fase que se probaron> |
| Veredicto | apta para `master` · apta con observaciones · no apta |
| Fallas | <n> críticas · <n> altas · <n> medias · <n> bajas |

<2–3 líneas con lo más importante.>

## 2. Entorno

| Campo | Valor |
| --- | --- |
| Perfil | staging (sandbox, lecturas y escrituras) · production (solo lecturas salvo capacidades liberadas; D-027, D-028) |
| Fecha y hora | <AAAA-MM-DD HH:MM> |
| Quién | Reviewer · usuario (smoke manual, D-010) |
| `tools/env-check.ps1` | <resumen: n ok, n advertencias, n errores> |
| Cuota al empezar | 5 h <n> % · semanal <n> % |
| Versiones | Python <x>, Node <x>, Claude Code <x>, navegador <x> |

## 3. Pruebas ejecutadas

| Tipo | Comando o sección | Resultado | Duración |
| --- | --- | --- | --- |
| Integración | `tools/qa-analysis/run-integration.ps1 -Phase <n>` | <n> ok / <n> fallas | <s> |
| E2E | `tools/qa-analysis/run-e2e.ps1 -Phase <n>` | <n> ok / <n> fallas | <s> |
| Smoke | `SMOKE_MANUAL.md` § fase <n> (<perfil>) | <n> ok / <n> fallas | <min> |

## 4. Resultados

- Totales: <n> pruebas, <n> ok, <n> fallas, <n> omitidas (con motivo).
- Cobertura de "Terminada cuando" del plan de la fase:

  | Criterio del plan | Cubierto por | Estado |
  | --- | --- | --- |
  | <criterio> | <prueba o paso del smoke> | ✓ · ✗ · sin cubrir |

## 5. Fallas

### F-<nn> · <título corto>

| Campo | Valor |
| --- | --- |
| Severidad | crítica · alta · media · baja |
| Dónde | <capacidad, pantalla o archivo:línea> |

- **Reproducción:** <pasos numerados, desde un estado conocido>.
- **Esperado:** <qué debía pasar>.
- **Obtenido:** <qué pasó>.
- **Evidencia:** `reports/artifacts/<archivo>` (captura, log, traza de Playwright).
- **Causa probable:** <hipótesis con su evidencia; "desconocida" si no hay>.

## 6. Recomendación

<Qué corregir antes del PR a `master`, en qué orden y qué puede esperar. Riesgos que quedan abiertos.>
