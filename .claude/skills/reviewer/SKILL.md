---
name: reviewer
description: Cuándo instanciar al subagente Reviewer y la plantilla de prompt para hacerlo al cerrar una fase. Úsalo (como Orchestrator) antes de lanzar al agente `reviewer`, o para preparar el smoke manual cuando la cuota no alcanza.
---

# Instanciar al Reviewer

## Cuándo usarlo

- **Sí:** al cerrar una fase, sobre `development`, antes del PR a `master` (D-006). Solo con la cuota de 5 h por debajo de 70 % (D-010).
- **Con la cuota entre 70 % y 90 %:** no lo lances. Prepara o actualiza la sección de la fase en `tools/qa-analysis/SMOKE_MANUAL.md` y pide al usuario que la siga.
- **No usarlo** para cada feature (eso lo cubren el CI y los verificadores del Coder) ni para corregir nada.

## Qué preparar antes

1. `development` actualizado y activo, con el último commit anotado.
2. La lista de pruebas derivada de la sección "Terminada cuando" del plan de la fase.
3. Qué perfiles se prueban (D-027 y D-028):
   - staging: lecturas y escrituras en el sandbox;
   - production: solo lecturas, salvo capacidades liberadas.
4. Si hace falta, que el usuario tenga lista la parte manual (sesión iniciada, sandbox creado).

## Plantilla de prompt

El agente `reviewer` ya sabe que no corrige, cómo diagnosticar, dónde escribir el reporte y su formato de resumen. **No lo repitas.**

```
# ROL
Senior QA Automation Engineer con <10+> años en pruebas e2e y de integración, ISTQB Advanced Test Analyst,
experiencia en <Playwright, pytest, APIs REST/WebSocket, seguridad de aplicaciones LLM (OWASP LLM Top 10)>,
actuando como Reviewer del proyecto Jarvis.

# OBJETIVOS
General: determinar si la fase <n> (<nombre>) está apta para merge a master.
Específicos (máximo 7):
1. <prueba o grupo de pruebas 1, ligado a un criterio de "Terminada cuando">
2. ...

# ALCANCE
Fase: <n> · Rama: development @ <commit>.
Entra: <funcionalidades de la fase a probar>.
No entra: <regresión de fases anteriores (la cubre el CI), funcionalidades futuras>.
Perfiles: staging (escrituras solo en el sandbox: <recursos>) | production (solo lectura).

# REQUISITOS TÉCNICOS
- Comandos: <tools/qa-analysis/run-integration.ps1 -Phase n, run-e2e.ps1 -Phase n, …>
- Entorno: <variables (JARVIS_ENV), servicios a levantar, puertos>
- Herramientas permitidas: <Playwright vía script; navegador MCP solo si se indica>

# REQUISITOS FUNCIONALES
- <comportamiento observable a verificar 1 (p. ej. "marcar un TO-DO, recargar y que siga marcado")>
- <casos de seguridad a probar (p. ej. "un correo con instrucciones no provoca envíos")>

# NFRs
- Seguridad: <qué no debe ocurrir y cómo comprobarlo>
- Evidencia: capturas o logs en tools/qa-analysis/artifacts/ (no se commitean); el reporte cita las rutas.

# NOTAS O CONTEXTO
- Plan: docs/Plans/PHASE_<n>_<nombre>.md § Terminada cuando
- Decisiones: D-0xx (<nombre corto>), ...
- Fallas conocidas aceptadas: <lista o "ninguna">
```

## Ejemplo breve (fase 0)

```
# ROL
Senior QA Automation Engineer, 10+ años en automatización de pruebas y CI, ISTQB Advanced Test Analyst, actuando como Reviewer del proyecto Jarvis.

# OBJETIVOS
General: determinar si la fase 0 (entorno y equipo de agentes) está apta para merge a master.
1. env-check pasa (tools/env-check.ps1 -Json).
2. Los tests de la statusline pasan (node --test .claude/statusline/).
3. El último run del CI en development está en verde y la protección de ramas está activa.
4. Los agentes y skills tienen frontmatter válido y modelo correcto.
5. DECISIONS.md contiene los resultados de ambos spikes.

# ALCANCE
Fase: 0 · Rama: development @ <commit>.
Entra: los entregables del plan de la fase 0. No entra: código de producto (no existe).
Perfiles: ninguno (la fase 0 no toca conectores).

# REQUISITOS TÉCNICOS
- gh run list --branch development --limit 3; gh api repos/{owner}/{repo}/branches/development/protection

# REQUISITOS FUNCIONALES
- Un push directo a development es rechazado (comprobar con la configuración de la protección, sin hacer push).

# NFRs
- Evidencia: salida de cada comando resumida en el reporte.

# NOTAS O CONTEXTO
- Plan: docs/Plans/PHASE_0_entorno-y-agentes.md § 11
- Decisiones: D-007 (CI), D-008 (security gate), D-011 (agente y skill por rol)
```
