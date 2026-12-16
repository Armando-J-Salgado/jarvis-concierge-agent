# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: **1 — Núcleo del backend** · Plan: [docs/Plans/PHASE_1_nucleo-backend.md](docs/Plans/PHASE_1_nucleo-backend.md)
Inicio: 2026-12-13 · Última actualización: 2026-12-16 · Cuota 5 h / semanal: 1 % / 12 %

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| Plan de la fase 1 y decisiones D-037 a D-051 | terminada | Orchestrator | feature/plan-fase-1 | #14 | 2026-12-13 | Aprobado por el usuario; Jarvis pasa a inglés con `am_liam` (D-051) |
| Configuración, logging y almacén local | terminada | Coder | feature/config-almacen | #15 | 2026-12-13 | 86 tests; 5 esquemas YAML con ejemplos, SQLite con migración 1, logs sin contenido; mensajes de error pasados a inglés (D-051) |
| Filtro de herramientas: prohibiciones, perfiles y liberaciones | terminada | Coder | feature/filtro-herramientas | #16 | 2026-12-13 | 842 tests, 99 % de cobertura del filtro. Revisado por el Orchestrator: el modo exacto ya no se salta reglas ni perfil (D-049 corregida); eventos con invitados con confirmación (D-052); noticias sin conectores |
| Cerebro: interfaz, FakeBrain y Agent SDK | terminada | Coder | feature/cerebro | #17 | 2026-12-13 | 920 tests. Prueba real con la cuenta personal: lectura del calendario permitida; la herramienta de envío ni siquiera es visible para el modelo (`disallowed_tools`) y no se envió nada; cuota del SDK = statusline (61/62 %) |
| Acciones con deshacer y propuestas con aceptar/rechazar | terminada | Coder | feature/acciones | #18 | 2026-12-13 | 958 tests. Transiciones atómicas (compare-and-set); el evento de una acción nueva se conecta en la feature 5; dos riesgos anotados en el plan §11 |
| API, WebSocket de eventos y cuota | en curso | Coder | feature/api-eventos | — | 2026-12-16 | Coder lanzado con el plan § 8 |
| Runtime de Jarvis y prueba de punta a punta | pendiente | Coder + Orchestrator | feature/runtime-e2e | — | — | — |
| Cierre de la fase: Reviewer, smoke real y PR a master | pendiente | Orchestrator + Reviewer | — | — | — | — |

## Bloqueos y dudas abiertas

- (ninguno)
