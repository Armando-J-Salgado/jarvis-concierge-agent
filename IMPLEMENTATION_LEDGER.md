# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: **0 — Entorno y equipo de agentes** · Plan: [docs/Plans/PHASE_0_entorno-y-agentes.md](docs/Plans/PHASE_0_entorno-y-agentes.md)
Inicio: 2026-12-13 · Última actualización: 2026-12-13 · Cuota 5 h / semanal: 22 % / 5 % (statusline, 2026-12-13 19:16)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| Documentos base del equipo | terminada | Orchestrator | feature/docs-base | #1 | 2026-12-13 | CLAUDE.md, GLOSSARY, DECISIONS (D-001 a D-028), ledger, handoff, READMEs, .gitignore, .gitattributes |
| Equipo de agentes (agentes y skills) | terminada | Orchestrator | feature/equipo-agentes | #2 | 2026-12-13 | Verificada: el Context manager, instanciado con su plantilla, citó D-012 y D-013 con su ubicación. El bloqueo de Gmail está activo |
| Spike del cerebro: SDK o CLI, conectores, bloqueo y cuota | terminada | Orchestrator | feature/spike-cerebro | #3 | 2026-12-13 | Agent SDK con suscripción; conectores OK (Notion = workspace personal); filtro con hook PreToolUse; cuota vía RateLimitEvent. D-029 a D-033 |
| Lectura de cuota en la statusline | terminada | Coder | feature/lectura-cuota | #4 | 2026-12-13 | 21 tests en verde; confirmada con el payload real (D-034). Cuota visible en la statusline y en `.claude/state/quota.json` |
| Comprobación de entorno | terminada | Coder | feature/env-check | #5 | 2026-12-13 | 11 ✓ en esta PC, exit 0, JSON válido; errores y advertencias probados con shims |
| Esqueleto del backend (uv, Python 3.12, linters) | terminada | Coder | feature/backend-base | #6 | 2026-12-13 | uv + hatchling (layout src); ruff, pyright y pytest en verde; Python 3.12.10 |
| Spike de voz: Whisper y Kokoro en Windows | terminada | Coder + Orchestrator | feature/spike-voz | #7 | 2026-12-13 | Funciona sin PyTorch: síntesis 0.48× tiempo real, transcripción exacta en ~2.3–2.9 s, 1.15 GB en disco; `av<19` (D-035) |
| CI con security gate, gitleaks local y protección de ramas | terminada | Coder + Orchestrator | feature/ci-seguridad | #8 | 2026-12-13 | CI de 3 etapas + `security-gate` (D-036). Ruleset del usuario sin bypass: push directo rechazado (GH013); PR de prueba #10 con secreto falso → gitleaks y security-gate en rojo, merge BLOCKED, cerrado sin merge |
| Carpeta de QA (tools/qa-analysis) | terminada | Coder | feature/qa-analysis | #9 | 2026-12-13 | Smoke manual de la fase 0 (8 pasos), plantilla de reporte y runners e2e/integración con su interfaz (marcadores, exit 0) |
| Cierre de la fase: Reviewer, decisiones y PR a master | en revisión | Orchestrator + Reviewer | feature/cierre-fase-0 | — | 2026-12-13 | Reviewer: apto con observaciones (F-01 resuelta, F-02 aceptada), reporte en `tools/qa-analysis/reports/fase-0_2026-12-13.md`. Falta el OK del usuario al PR `development` → `master` |

## Bloqueos y dudas abiertas

- Ninguno. (D-030 aprobada el 2026-12-13; los agentes ya cargan en la sesión.)
