# Handoff

> Contexto para retomar el trabajo si se agota la cuota (5 h o semanal), al pausar o al terminar una sesión con trabajo pendiente (D-023).
> Solo lo escribe el Orchestrator. Es un solo archivo y se sobrescribe cada vez. Cuando no hay nada pendiente, contiene únicamente la línea de estado vacío.

## Handoff — 2026-12-28 21:30

- Motivo: pausa pedida por el usuario; hará las pruebas de voz después.
- Fase y feature en curso: 6B (palabra de activación) · 4 · Cierre.
- Rama y último commit de código: `development` · `4366482` (PR #82). Todo está integrado; no hay ramas de código a medias.
- Hecho: "Hey Jarvis" en el servidor (#80) y en el dashboard (#81), revisión del Reviewer y corrección de sus ocho fallas (#82). Pasan 2706 pruebas del servidor, 33 de integración, 861 del dashboard y 73 en el navegador.
- A medias: solo faltan las pruebas del usuario.

### Pruebas pendientes (las hace el usuario, con la PC enchufada)

Tabla completa en `tools/qa-analysis/SMOKE_MANUAL.md`, "Fase 6B". Leen el calendario y el correo reales y gastan cuota de Claude. Lo esencial:

1. **Orden completa (6B.2 y 6B.3):** "Hey Jarvis, what is on my calendar tomorrow?", de corrido y también con una pausa tras la frase.
2. **Seguir sin la frase (6B.4):** al terminar la respuesta, "What about Friday?".
3. **Interrumpir a Jarvis 5 veces (6B.5):** "Hey Jarvis" y otra orden mientras habla. Anotar cuántas veces se calla y si el texto de la orden trae palabras de Jarvis. Con voz sintética queda a veces una palabra suelta delante ("that open my mail").
4. **El resto de la tabla (6B.1 y 6B.6 a 6B.10):** recargar, no decir nada, `Esc`, apagar, segunda pestaña y Mute.
5. **Ambiente, 30 minutos sin decir la frase:** anotar la hora de cada activación. Mínimo: ninguna falsa. Es la primera medida larga sin los filtros del navegador; las dos anteriores fueron con filtros (D-126).
6. **Sonido de espera (D-124):** confirmar que gusta en uso real.

Para arrancar (PowerShell, desde `backend/`; el dashboard ya construido se abre en `http://127.0.0.1:8765/`):

```powershell
$env:JARVIS_ENV = 'staging'; $env:JARVIS_BRAIN = 'sdk'; $env:JARVIS_VOICE = 'real'
uv run python -m jarvis
```

### Siguiente paso concreto

1. Preguntar al usuario si ya hizo las pruebas o si quiere que el Orchestrator arranque Jarvis. No arrancarlo sin su OK: el 2026-12-28 dijo que no por el momento.
2. Con los resultados: anotar las medidas en D-126. Si algo falla, corregirlo en una rama nueva desde `development`.
   - Si la palabra suelta al interrumpir molesta: `INTERRUPT_PRE_BLOCKS` en `frontend/src/voice/blocks.ts`. De 0 a 320 ms dio casi igual en la medición, así que quizá haga falta otra solución.
   - Si hay activaciones falsas: `wake.threshold` en `voz.yaml` (0.8).
3. Si todo pasa: limpiar ledger y handoff, abrir el PR `development` → `master` y esperar el OK explícito del usuario.

### Otros datos

- Decisiones o dudas abiertas: ninguna decisión pendiente. La fase 7 no empieza sin indicación del usuario; el resto está en "Bloqueos y dudas abiertas" del ledger.
- Leer primero: `IMPLEMENTATION_LEDGER.md`, `tools/qa-analysis/reports/phase6b-2026-12-28.md` (§ 5 y § 8), D-125 y D-126.
- Agentes en vuelo: ninguno. El Reviewer entregó su reporte.
- Docker Desktop quedó encendido (lo usa la revisión de secretos) y con él los contenedores de otro proyecto del usuario. Para liberar memoria antes de la prueba se puede cerrar.

<!--
Plantilla (copiar al escribir un handoff y borrar la línea "Sin trabajo pendiente."):

## Handoff — <AAAA-MM-DD HH:MM>
- Motivo: cuota 5 h | cuota semanal | pausa | fin de sesión
- Fase y feature en curso: <fase> · <feature con su nombre del ledger>
- Rama y último commit: <rama> · <hash> <mensaje>
- Hecho: <lista breve>
- A medias: <qué, con archivo:línea si aplica>
- Siguiente paso concreto: <acción exacta para retomar>
- Decisiones o dudas abiertas: <lista; enlazar D-xxx si aplica>
- Leer primero: <archivos>
- Agentes en vuelo: <rol, qué se le pidió, si su reporte llegó o no>
-->
