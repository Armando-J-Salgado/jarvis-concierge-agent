# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: **0 — Entorno y equipo de agentes** · Plan: [docs/Plans/PHASE_0_entorno-y-agentes.md](docs/Plans/PHASE_0_entorno-y-agentes.md)
Inicio: 2026-12-13 · Última actualización: 2026-12-13 · Cuota 5 h / semanal: 17 % / 4 % (medida en el spike; la lectura automática llega con la feature 4)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| Documentos base del equipo | terminada | Orchestrator | feature/docs-base | #1 | 2026-12-13 | CLAUDE.md, GLOSSARY, DECISIONS (D-001 a D-028), ledger, handoff, READMEs, .gitignore, .gitattributes |
| Equipo de agentes (agentes y skills) | en revisión | Orchestrator | feature/equipo-agentes | #2 | 2026-12-13 | Mergeado. Falta instanciar al Context manager: los agentes se cargan al reiniciar la sesión. El bloqueo de Gmail ya está activo |
| Spike del cerebro: SDK o CLI, conectores, bloqueo y cuota | terminada | Orchestrator | feature/spike-cerebro | #3 | 2026-12-13 | Agent SDK con suscripción; conectores OK (Notion = workspace personal); filtro con hook PreToolUse; cuota vía RateLimitEvent. D-029 a D-033 |
| Lectura de cuota en la statusline | pendiente | Coder | feature/lectura-cuota | — | — | — |
| Comprobación de entorno | pendiente | Coder | feature/env-check | — | — | — |
| Esqueleto del backend (uv, Python 3.12, linters) | pendiente | Coder | feature/backend-base | — | — | — |
| Spike de voz: Whisper y Kokoro en Windows | pendiente | Coder + Orchestrator | feature/spike-voz | — | — | — |
| CI con security gate, gitleaks local y protección de ramas | pendiente | Coder + Orchestrator | feature/ci-seguridad | — | — | — |
| Carpeta de QA (tools/qa-analysis) | pendiente | Coder | feature/qa-analysis | — | — | — |
| Cierre de la fase: Reviewer, decisiones y PR a master | pendiente | Orchestrator + Reviewer | — | — | — | — |

## Bloqueos y dudas abiertas

- D-030 (aislamiento del runtime con plugin local) espera el visto bueno del usuario.
- Reiniciar la sesión de Claude Code para que carguen los agentes `coder`, `context-manager` y `reviewer` (necesario antes de la feature de lectura de cuota).
