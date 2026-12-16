# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: **1 — Núcleo del backend** · Plan: [docs/Plans/PHASE_1_nucleo-backend.md](docs/Plans/PHASE_1_nucleo-backend.md)
Inicio: 2026-12-13 · Última actualización: 2026-12-16 · Cuota 5 h / semanal: 9 % / 13 %

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |
| Plan de la fase 1 y decisiones D-037 a D-051 | terminada | Orchestrator | feature/plan-fase-1 | #14 | 2026-12-13 | Aprobado por el usuario; Jarvis pasa a inglés con `am_liam` (D-051) |
| Configuración, logging y almacén local | terminada | Coder | feature/config-almacen | #15 | 2026-12-13 | 86 tests; 5 esquemas YAML con ejemplos, SQLite con migración 1, logs sin contenido; mensajes de error pasados a inglés (D-051) |
| Filtro de herramientas: prohibiciones, perfiles y liberaciones | terminada | Coder | feature/filtro-herramientas | #16 | 2026-12-13 | 842 tests, 99 % de cobertura del filtro. Revisado por el Orchestrator: el modo exacto ya no se salta reglas ni perfil (D-049 corregida); eventos con invitados con confirmación (D-052); noticias sin conectores |
| Cerebro: interfaz, FakeBrain y Agent SDK | terminada | Coder | feature/cerebro | #17 | 2026-12-13 | 920 tests. Prueba real con la cuenta personal: lectura del calendario permitida; la herramienta de envío ni siquiera es visible para el modelo (`disallowed_tools`) y no se envió nada; cuota del SDK = statusline (61/62 %) |
| Acciones con deshacer y propuestas con aceptar/rechazar | terminada | Coder | feature/acciones | #18 | 2026-12-13 | 958 tests. Transiciones atómicas (compare-and-set); el evento de una acción nueva se conecta en la feature 5; dos riesgos anotados en el plan §11 |
| API, WebSocket de eventos y cuota | terminada | Coder | feature/api-eventos | #20 | 2026-12-16 | 1055 tests. Servidor local con token, Host y Origin; una orden a la vez; eventos por WebSocket sin contenido. El token salía en los logs de uvicorn: redactado (D-046). El cerebro real ya registra acciones (faltaba `on_executed`) |
| Runtime de Jarvis y prueba de punta a punta | en curso | Coder + Orchestrator | feature/runtime-e2e | — | 2026-12-16 | `SYSTEM.md` redactado por el Orchestrator, espera la aprobación del usuario; Coder con el resto del plan § 9 y los tres pendientes de abajo |
| Cierre de la fase: Reviewer, smoke real y PR a master | pendiente | Orchestrator + Reviewer | — | — | — | — |

## Bloqueos y dudas abiertas

- Para la feature "Runtime de Jarvis y prueba de punta a punta": (1) deshacer, aceptar o rechazar una acción inexistente o en un estado inválido responde 202 y no emite nada, así que el cliente no ve el resultado; se agrega un evento `error` con el motivo. (2) Los logs de `actions/` y `brain/hooks.py` pasan el nombre de la excepción en el extra `error`, que el formatter descarta; se cambia a `reason`. (3) `GET /actions` devuelve `reason: null` porque el almacén no guarda el motivo.
