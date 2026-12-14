# Jarvis

Jarvis es un concierge personal que corre en tu PC con Windows. Cada mañana junta tu correo de Gmail, tu Google Calendar, tus TO-DOs de Notion y titulares de noticias; te los dice en voz alta y ejecuta por ti acciones de organización: limpiar el correo, mover TO-DOs, agendar reuniones. Se opera por voz desde un dashboard web local.

El cerebro es Claude, usado con la suscripción de la cuenta personal a través de sus conectores de claude.ai. La voz es 100 % local (Whisper para escuchar y Kokoro para hablar). Lo único que se paga es la suscripción de Claude.

## Estado

**Fase 0 — Entorno y equipo de agentes** (en curso). Aún no hay instrucciones de uso; llegan en la fase 7. El avance en vivo está en [IMPLEMENTATION_LEDGER.md](IMPLEMENTATION_LEDGER.md).

## Documentos

| Documento | Para qué |
| --- | --- |
| [Documento de diseño v1](docs/Jarvis%20—%20Documento%20de%20diseño%20v1.md) | Qué es Jarvis y cómo se comporta |
| [Plan general](docs/Plans/GENERAL_PLAN.md) | Las fases del desarrollo |
| [IMPLEMENTATION_LEDGER.md](IMPLEMENTATION_LEDGER.md) | El avance de la fase activa |
| [DECISIONS.md](DECISIONS.md) | Las decisiones que guían el desarrollo |
| [GLOSSARY.md](GLOSSARY.md) | Los términos del proyecto |
| [CLAUDE.md](CLAUDE.md) | Las reglas para los agentes de desarrollo |
| [HANDOFF.md](HANDOFF.md) | El punto de retome tras una pausa |

## Estructura

```
backend/    servidor Python (FastAPI, cerebro, voz)       — ver backend/README.md
frontend/   dashboard React                               — ver frontend/README.md
.github/    workflow de CI con security gate              — ver tools/ci/README.md
tools/      scripts de entorno, CI, QA y spikes           — ver tools/README.md
docs/       diseño, wireframe y planes
.claude/    equipo de agentes de desarrollo (agentes, skills, statusline)
```
