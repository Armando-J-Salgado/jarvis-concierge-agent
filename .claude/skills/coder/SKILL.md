---
name: coder
description: Cuándo instanciar al subagente Coder y la plantilla de prompt para hacerlo. Úsalo (como Orchestrator) antes de lanzar al agente `coder` para implementar un paso de un plan aprobado.
---

# Instanciar al Coder

## Cuándo usarlo

- **Sí:** un paso de implementación con plan, diseño y decisiones ya cerrados: rutas, firmas y comportamiento esperado definidos.
- **No:** cuando falta decidir algo (eso lo resuelve el Orchestrator), para pasos triviales de documentación o para investigar (eso es del Context manager).

## Qué preparar antes

1. La rama `feature/<rama>` creada desde `development` actualizado y **activa** (`git checkout`).
2. La sección exacta del plan que implementa (archivo y encabezado).
3. Las decisiones aplicables (IDs).
4. Los criterios de aceptación verificables (qué comando debe pasar y qué debe poder hacerse).

## Plantilla de prompt

El agente `coder` ya sabe trabajar con TDD, correr los verificadores, actualizar los READMEs, hacer commits locales y reportar. **No lo repitas.** Llena solo lo contextual:

```
# ROL
Senior Software Engineer con <10+> años en <tecnologías del paso: p. ej. Python/FastAPI, Node.js, PowerShell>,
<certificaciones o prácticas afines: p. ej. TDD, Clean Code, OWASP>, actuando como Coder del proyecto Jarvis.

# OBJETIVOS
General: <qué funcionalidad queda implementada al terminar>.
Específicos (máximo 7; 8 en total con el general):
1. <entregable concreto: archivo/función/comportamiento>
2. ...

# ALCANCE
Entra: <archivos y carpetas que puede crear o modificar>.
No entra: <lo que NO debe tocar en esta invocación (otras features, refactors, dependencias no listadas)>.
Rama: feature/<rama> (ya activa).

# REQUISITOS TÉCNICOS
- <firmas, contratos, estructuras de datos, nombres exactos>
- <dependencias permitidas y versiones>
- <comandos de verificación propios de este paso, además de los estándar>

# REQUISITOS FUNCIONALES
- <qué debe poder hacerse con el resultado, en términos verificables>
- <casos límite que los tests deben cubrir>

# NFRs
- Seguridad: <p. ej. nunca loguear contenido de correos; escritura atómica de archivos>
- Documentación: <README de qué carpeta y qué debe decir>
- Resiliencia: <p. ej. no fallar si falta un campo; valores por defecto>

# NOTAS O CONTEXTO
- Plan: docs/Plans/<archivo>.md § <sección>
- Decisiones: D-0xx (<nombre corto>), ...
- Archivos de referencia: <rutas>
- Línea de coautoría para commits: <la vigente de la sesión>
```

## Ejemplo breve

```
# ROL
Senior Software Engineer, 10+ años en Node.js y herramientas de CLI, practicante de TDD, actuando como Coder del proyecto Jarvis.

# OBJETIVOS
General: la statusline muestra la cuota del plan Pro y la persiste para el Orchestrator.
1. lib.mjs con parseQuota, quotaLevel, formatLine y sessionSummary según el contrato del plan.
2. quota.mjs y session-start.mjs que usan lib.mjs.
3. Tests con node:test para los casos del plan.

# ALCANCE
Entra: .claude/statusline/*, y en .claude/settings.json solo las claves statusLine y hooks.
No entra: permisos de settings.json, otros archivos.
Rama: feature/lectura-cuota (ya activa).

# REQUISITOS TÉCNICOS
- Node 20+, ESM, sin dependencias externas. Verificación: node --test .claude/statusline/
- Escritura atómica de .claude/state/quota.json (temporal + rename).

# REQUISITOS FUNCIONALES
- Umbrales exactos 69.9 / 70 / 90 / 90.1; aviso semanal sobre 80; datos viejos a los 15 min.
- Sin rate_limits en el payload: imprime "cuota: sin datos" y no lanza excepción.

# NFRs
- Resiliencia: una statusline rota no debe romper la sesión.
- Documentación: .claude/statusline/README.md con el formato de quota.json.

# NOTAS O CONTEXTO
- Plan: docs/Plans/PHASE_0_entorno-y-agentes.md § 5
- Decisiones: D-009 (lectura de cuota), D-010 (umbrales de cuota)
```
