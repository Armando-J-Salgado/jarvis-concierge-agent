# Ledger de implementación

> Avance real de la fase activa. Solo lo escribe el Orchestrator, en cada cambio de estado (D-022).
> Estados: `pendiente` · `en curso` · `en revisión` · `terminada`.

Fase activa: ninguna · Última fase cerrada: 2 — Dashboard base y TO-DOs (PR #33 a `master`, 2026-12-19; reporte en `tools/qa-analysis/reports/phase2-2026-12-19.md`; production con la estructura "Jarvis" y `todos_notion` liberado tras D-064 y su smoke real)

| Feature | Estado | Agente | Rama | PR | Actualizado | Nota |
| --- | --- | --- | --- | --- | --- | --- |

## Bloqueos y dudas abiertas

- Mejoras anotadas para la fase 3: normalizar los `data_source_id` con guiones de `fuentes-notion` (hoy el Refresh vuelve a leer las bases cada vez); tras una escritura, el modelo a veces responde con datos viejos (el panel sí queda bien); una propuesta de borrado deshecha no se puede volver a proponer sin deshacer el finalizar.
- Restos en el sandbox que el usuario puede borrar a mano: la base "TO-DOs" vieja dentro de "Sandbox Project A", la vista "Overview", "Jarvis Smoke Project" y "Review Smoke" (Finished) con sus TO-DOs, y el TO-DO de inyección del Reviewer. Jarvis no los usa.
