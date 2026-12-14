# .claude — equipo de agentes de desarrollo

Configuración de Claude Code para **desarrollar** Jarvis. No es la configuración de Jarvis en ejecución, que vive en `backend/runtime/` y carga sus skills como plugin local (D-030).

| Ruta | Qué es |
| --- | --- |
| `agents/` | Subagentes: `coder` (Haiku), `context-manager` (Haiku) y `reviewer` (Sonnet). Fijan el modelo, las herramientas y las capacidades permanentes (D-011) |
| `skills/orchestrator/` | El protocolo de la sesión principal: cuota, despacho, grilling, ciclo de feature y de fase, ledger y handoff |
| `skills/<rol>/` | Cuándo instanciar cada subagente y la plantilla de su prompt (ROL · OBJETIVOS · ALCANCE · REQUISITOS TÉCNICOS · REQUISITOS FUNCIONALES · NFRs · NOTAS O CONTEXTO) |
| `settings.json` | Permisos del proyecto. Bloquea enviar, reenviar o responder correos y crear borradores también en desarrollo. Conecta la statusline de cuota y el hook `SessionStart` |
| `statusline/` | Lectura de cuota: la statusline y el resumen al iniciar sesión (D-009, D-010). Ver su README |
| `state/` | Estado local (por ejemplo `quota.json`); ignorado por Git |

Los cambios a agentes o skills los hace el Orchestrator (son diseño). Claude Code los carga al iniciar sesión: tras modificarlos, conviene reiniciar la sesión.
