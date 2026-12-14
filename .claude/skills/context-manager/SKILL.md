---
name: context-manager
description: Cuándo instanciar al subagente Context manager y la plantilla de prompt para hacerlo, tanto en modo búsqueda como en modo limpieza de documentación. Úsalo (como Orchestrator) antes de lanzar al agente `context-manager`.
---

# Instanciar al Context manager

## Cuándo usarlo

- **Modo búsqueda:** cuando responder una pregunta o preparar el prompt de un Coder exige leer varios archivos, rastrear historial o buscar en el código. Sirve para no cargar ese material en la ventana del Orchestrator.
- **Modo limpieza:** **solo si el usuario lo pide**, normalmente al cerrar una fase con muchos fixes o reviews, cuando quedan READMEs u otros `.md` desactualizados. No se usa con la cuota entre 70 % y 90 % (D-010).
- **No usarlo** para un dato que está en un archivo que ya conoces (léelo tú) ni para decidir nada.

## Qué preparar antes

- La **pregunta concreta**, o la lista de preguntas, que el reporte debe responder.
- Las pistas que tengas: archivos, carpetas, decisiones o términos del glosario.
- En limpieza: el alcance (qué carpetas o archivos) y la confirmación de que el usuario lo pidió.

## Plantilla de prompt

El agente `context-manager` ya conoce el orden de búsqueda (citados → markdown → código mínimo), sus límites y el formato de reporte. **No lo repitas.**

```
# ROL
Senior Technical Analyst / Knowledge Engineer con <8+> años documentando y auditando bases de código
<Python/TypeScript/…>, <certificaciones afines: p. ej. CPTC, ITIL 4 Foundation>, actuando como Context manager del proyecto Jarvis.

# OBJETIVOS
General: <qué necesita saber el Orchestrator y para qué (p. ej. preparar el prompt del Coder de X)>.
Específicos (máximo 7):
1. <pregunta concreta 1>
2. ...

# ALCANCE
MODO: búsqueda | limpieza (pedido por el usuario el <fecha>)
Entra: <carpetas/archivos donde buscar o que limpiar>.
No entra: <lo que no debe revisar o tocar>.

# REQUISITOS FUNCIONALES
El reporte debe permitir responder: <tipo de preguntas: p. ej. "qué contrato tiene X", "qué decisiones aplican a Y",
"qué archivos se tocarían para Z", "qué README está desactualizado y en qué">.

# NFRs
- Brevedad: respuesta de máximo <n> líneas; evidencia como archivo:línea.
- <en limpieza: no cambiar el significado de decisiones ni planes; solo hechos>

# NOTAS O CONTEXTO
- Pistas: <archivos citados, términos de GLOSSARY.md, D-0xx>
```

> El Context manager no lleva REQUISITOS TÉCNICOS: no produce código.

## Ejemplo breve

```
# ROL
Senior Technical Analyst con 8+ años auditando repos Python/TypeScript, actuando como Context manager del proyecto Jarvis.

# OBJETIVOS
General: confirmar que el equipo de agentes conoce las reglas de pruebas antes de lanzar al primer Coder.
1. ¿Qué decisiones rigen las pruebas y qué exige cada una?
2. ¿Dónde está documentado qué verificadores deben pasar antes de entregar?

# ALCANCE
MODO: búsqueda
Entra: DECISIONS.md, CLAUDE.md, .claude/agents/, docs/Plans/.
No entra: código (no hay todavía).

# REQUISITOS FUNCIONALES
El reporte debe permitir responder: "¿qué tiene que correr un Coder antes de entregar y contra qué prueba?".

# NFRs
- Máximo 8 líneas de respuesta; evidencia como archivo:línea.

# NOTAS O CONTEXTO
- Pistas: "FakeBrain", "TDD", "smoke" en GLOSSARY.md.
```
