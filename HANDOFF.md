# Handoff

> Contexto para retomar el trabajo si se agota la cuota (5 h o semanal), al pausar o al terminar una sesión con trabajo pendiente (D-023).
> Solo lo escribe el Orchestrator. Es un solo archivo y se sobrescribe cada vez. Cuando no hay nada pendiente, contiene únicamente la línea de estado vacío.

## Handoff — 2026-12-23 01:30
- Motivo: pausa (fin de sesión a pedido del usuario).
- Fase y feature en curso: 6 — Voz y esfera · feature 1 "Voz en el backend" terminada (#64); sigue la feature 2 "Esfera 3D".
- Rama y último commit: `development` · `d48b7f7` feat: local voice backend with Whisper and Kokoro (#64). En `master` está la fase 5 (`026caff`, #62).
- Hecho en esta sesión:
  - fase 5 (resumen diario) completa y en `master`, con la cuota medida en D-098;
  - plan de la fase 6 aprobado (#63, D-099 a D-105);
  - voz en el backend: Whisper `small` con WER 0 en 5/5 frases y 2.57 s de media, Kokoro ~1 s por frase, carga en 5–6 s.
- A medias: nada. Todo está mergeado y el árbol limpio.
- Siguiente paso concreto:
  1. Leer la cuota.
  2. Crear `feature/esfera-3d` desde `development`.
  3. Lanzar el Coder de la feature 2 con la plantilla del skill `coder`, según `docs/Plans/PHASE_6_voz-y-esfera.md` § 5 y D-101 a D-103 y D-105.
  4. Después, la feature 3 (micrófono y voz en el dashboard, § 6) y el cierre (§ 7).
- **Referencias visuales de la esfera** (D-101, también en el plan § 1.1):
  - principal: https://cyber1443.github.io/jarvis-ai-orb-web-animation/ (código MIT en https://github.com/cyber1443/jarvis-ai-orb-web-animation);
  - partículas en órbita: https://codepen.io/natewiley/pen/GgONKy/;
  - partículas que se apartan del cursor: https://scrollhaus.ai/templates/3d/particle-sphere/;
  - ondas al escuchar: https://codeshack.io/ai-voice-command-ripple-canvas-js/.
  - La principal es el mejor ejemplo. Las otras muestran cómo se ven las partículas y las interacciones.
  - Colores por defecto: verde neón con aqua, configurables (D-102).
  - Las páginas de CodePen y CodeShack responden 403 a WebFetch. Se ven con el navegador de Playwright: CodePen en `https://codepen.io/natewiley/full/GgONKy`.
- Decisiones o dudas abiertas:
  - `small.en` sin evaluar: `uv run python scripts/voice_eval.py --download-small-en`; se adopta solo si es igual o mejor y más rápido (D-104). Lo decide el Orchestrator.
  - `/voice/speak` rechaza los saltos de línea, así que el frontend debe mandar frases de una línea (feature 3).
  - La limpieza del rezago va después de la fase 7 (D-099).
- Leer primero: `IMPLEMENTATION_LEDGER.md`, `docs/Plans/PHASE_6_voz-y-esfera.md`, `backend/src/jarvis/voice/README.md`, `frontend/README.md`.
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
