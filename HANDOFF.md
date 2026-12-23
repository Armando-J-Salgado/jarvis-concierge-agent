# Handoff

> Contexto para retomar el trabajo si se agota la cuota (5 h o semanal), al pausar o al terminar una sesión con trabajo pendiente (D-023).
> Solo lo escribe el Orchestrator. Es un solo archivo y se sobrescribe cada vez. Cuando no hay nada pendiente, contiene únicamente la línea de estado vacío.

## Handoff — 2026-12-23 14:20
- Motivo: pausa (handoff pedido por el usuario al terminar el proceso en curso).
- Fase y feature en curso: 6 — Voz y esfera · features 1 "Voz en el backend" (#64) y 2 "Esfera 3D" (#66) terminadas; sigue la 3 "Micrófono y voz en el dashboard".
- Rama y último commit: `development` · `8469fb1` feat: 3D orb with four states and a palette-driven dashboard (#66). En `master` sigue la fase 5 (#62).
- Hecho en esta sesión:
  - esfera 3D con sus cuatro estados, selector de colores y respaldo 2D, revisada en el navegador contra las referencias de D-101;
  - botones y paneles rediseñados con la paleta de la esfera (D-106); Noticias y Fechas ya muestran contenido a 1536×674;
  - pruebas: 389 tests de frontend, 28 e2e (`run-e2e.ps1 -Phase 6`), gitleaks y CI en verde.
- A medias: nada. Todo está mergeado, sin servidores ni agentes corriendo.
- Indicaciones del usuario: terminar la fase y **esperar indicaciones**; las dudas se guardan para presentárselas juntas. El PR a `master` se deja abierto sin mergear hasta su OK.
- Siguiente paso concreto:
  1. Leer la cuota.
  2. Crear `feature/voz-dashboard` desde `development`.
  3. Lanzar el Coder de la feature 3 con la plantilla del skill `coder`, según `docs/Plans/PHASE_6_voz-y-esfera.md` § 6, D-100, D-103 y D-104, y las notas de abajo.
  4. Después, el cierre (§ 7): medir latencia y disco, evaluar `small.en`, lanzar el Reviewer y abrir el PR a `master`.
- Notas de diseño para la feature 3 (salen de leer el código; aún no se implementan):
  - **Esfera:** `Orb` ya recibe `getLevel: () => number` (0 a 1, por cuadro) y `center` (hueco para el botón del micrófono). El estado de la voz (`listening`, `speaking`) manda sobre `orbStateFromStatus`.
  - **AudioWorklet y CSP:** la CSP es `default-src 'self'`. Vite convierte en `data:` los archivos de menos de 4 KB y el navegador bloquearía el worklet, así que debe salir como archivo de `/assets` (por ejemplo con `?url&no-inline`).
  - **Tamaño del audio:** 30 s en PCM16 mono a 16 kHz son 960 KB, dentro del límite de 1 MiB de `/voice/transcribe`.
  - **Cuándo hablar:** la respuesta llega por eventos `text` (deltas) y termina con `done` del mismo `command_id`; el resumen diario llega por la misma vía. Se habla solo lo que llega en vivo, nunca lo recuperado al recargar.
  - **Frases:** `/voice/speak` acepta de 1 a 600 caracteres sin caracteres de control. Hay que quitar los saltos de línea y partir las frases más largas.
  - **Errores:** `refusal()` de `frontend/src/api/client.ts` solo conserva el `code` si el detalle trae `reason`, y los de voz no lo traen (`voice_not_ready` trae `status`). Hay que ampliarlo. El cliente tampoco maneja cuerpos ni respuestas binarias.
  - **Teclado:** `Espacio` y `Enter` envían solo mientras se graba, y no deben interferir con la barra de órdenes ni con los diálogos.
  - **Reproducción:** el navegador exige un gesto del usuario antes de sonar; si el `AudioContext` sigue suspendido, se queda en texto.
- Decisiones o dudas abiertas:
  - **Para el usuario:** `.claude/agents/coder.md` dice que los textos de la UI van en español (D-014), pero D-051 los puso en inglés. ¿Se corrige el archivo? Mientras tanto se aclara en cada encargo.
  - **Para el usuario:** al cerrar la fase hace falta su prueba con voz real; aquí solo se puede probar con audio grabado o simulado.
  - `small.en` sin evaluar: `uv run python scripts/voice_eval.py --download-small-en`; se adopta solo si es igual o mejor y más rápido (D-104). Lo decide el Orchestrator.
  - La limpieza del rezago va después de la fase 7 (D-099).
- Datos prácticos:
  - eslint, tsc y vitest se pueden correr a la vez; el e2e completo tarda ~1.5 min;
  - `tools/ci/gitleaks.ps1` tardó 5.5 min en local (10 s en el CI): conviene lanzarlo en segundo plano.
- Leer primero: `IMPLEMENTATION_LEDGER.md`, `docs/Plans/PHASE_6_voz-y-esfera.md` § 6 y § 7, `frontend/src/orb/README.md`, `frontend/src/ui/README.md`, `backend/src/jarvis/voice/README.md`.
- Agentes en vuelo: ninguno.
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
