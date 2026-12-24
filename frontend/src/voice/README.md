# frontend/src/voice

La voz del dashboard (plan fase 6, feature 3; D-100, D-103, D-104, D-107, D-117, D-119): el micrófono al centro de la esfera graba una orden, la transcribe con el backend y la envía por la ruta normal (`POST /command`). La respuesta se prepara entera y se dice de corrido; el texto aparece cuando empieza la voz. Sin dependencias nuevas: Web Audio y `fetch`.

## Archivos clave

- `text.ts` (puro): `speakable(text)` quita Markdown, enlaces (se dicen como su texto), URLs (`link`) y caracteres de control. `createSentenceFeed()` acumula los deltas y devuelve frases completas (`push`), y lo que queda al final (`flush`); `MAX_SPOKEN = 240`: las frases más largas se parten en una coma, un espacio o el límite. `createChunkFeed()` junta las frases en trozos de hasta `MAX_CHUNK = 400` caracteres (el backend acepta 600), sin cortar una frase, y saca cada trozo en cuanto se llena.
- `start.ts` (puro): `mayStart(input)`, la regla de cuándo empieza a sonar una respuesta (ver abajo). `SHORT_ANSWER = 600`.
- `wav.ts` (puro): `encodeWav(samples, rate)`, PCM16 mono con cabecera de 44 bytes; recorta a [-1, 1].
- `errors.ts`: `AudioDecodeError`, el WAV que el navegador no puede decodificar (el trozo se salta).
- `audio.ts` (navegador): `createVoiceAudio()`, con un solo `AudioContext` creado al primer uso. `startCapture` pide el micrófono y lo remuestrea a 16 kHz al parar (máx. 30 s). `decode(wav)` da el `Clip` con su duración (del `AudioBuffer`); `now()` es el reloj del sonido; `schedule(clip, when, signal)` reproduce el clip en ese instante del reloj y resuelve al terminar o al abortar. `unlock()` reanuda el contexto y espera 250 ms como máximo. `level()` es el RMS 0..1 del micrófono o del sonido.
- `capture-worklet.js`: el AudioWorklet que pasa los bloques del micrófono a la página (`?url&no-inline`; la CSP es `default-src 'self'`).
- `speaker.ts` (sin React): `createSpeaker({speak, audio, accepting, onState, onNotice, clock?})` → `handle(event)`, `stop()`, `dispose()`. Emite `SpeechState` = `{ phase: "idle" | "preparing" | "speaking", textShown, progress }` solo cuando cambia.
- `keys.ts` (puro): `voiceKeyAction`: Space o Enter envían mientras se graba; Escape cancela (grabando) o calla (preparando o hablando). Se ignora con `event.repeat`, con un `[role="dialog"]` abierto, o con el foco en un campo, un enlace u otro botón.
- `useVoice.ts`: el hook del dashboard. `phase` (`idle | starting | listening | transcribing`), `speech` (el `SpeechState`), `notice`, `seconds`, `muted` (en `localStorage`, clave `jarvis.voice.muted`), `available` (de `GET /voice`; si dice `loading` vuelve a preguntar cada 2 s), `getLevel`, y las acciones `start`, `send`, `cancel`, `stopSpeaking`, `toggleMuted`. Envía solo a los 30 s. Un cambio de `ordersSent` corta lo que suena.

Los componentes que lo usan están en `src/components/`: `MicButton.tsx` (el micrófono y ⓧ), `ReplyCaption.tsx` (el subtítulo de altura fija, con el desvanecimiento de `captionFade.ts`) y `VoiceToggle.tsx` (silencio).

## Cuándo empieza a sonar (D-117)

Los trozos se piden uno a uno, en cuanto se llenan (el motor tiene un candado), y se generan en orden. La respuesta empieza a sonar cuando `mayStart` lo permite:

- **Hasta 600 caracteres:** cuando la respuesta terminó y todos sus trozos están generados.
- **Más de 600:** cuando la respuesta terminó y `restante × 1.3 <= segundos de audio listos`. El restante se estima con la velocidad medida en los trozos ya generados de esa respuesta (segundos de generación por carácter); hace falta al menos un trozo medido.
- Los trozos suenan seguidos: cada clip se programa en el reloj del `AudioContext` justo al terminar el anterior.
- Una respuesta "termina" con `done` o `error` de esa orden, con `idle`, o con `thinking`/`acting` de otra orden. El resumen diario no publica `done`.

## Qué se ve y cuándo

- **Texto retenido:** mientras la voz prepara la respuesta, el texto no se muestra. El subtítulo dice "Preparing the answer…" (y la orden hablada, si la hay). El texto aparece justo al empezar el primer clip, nunca antes.
- **Texto al momento:** en silencio, sin voz, con un fallo de generación o de sonido (con su aviso), al pulsar ⓧ o `Esc`, si el usuario empieza a grabar, y a los 45 s de terminar la respuesta (la voz suena después).
- **Esfera:** `thinking` mientras prepara (y 20 cuadros por segundo, ver `../orb/`), `speaking` al sonar.
- **Un trozo rechazado** (400 o 500) se salta; un WAV que no decodifica también; otro error de generación o de sonido corta todo y avisa.
- **Respuesta vacía o solo de símbolos:** no se dice nada y el texto se muestra al momento.
- **Dos respuestas seguidas** suenan en orden, sin hueco. Una orden nueva (hablada, escrita o el resumen), ⓧ, `Esc` o el silencio cortan lo que suena; lo cortado no se retoma ni se vuelve a decir.
- **Trabajos de fondo** (Refresh, triage) no cortan la voz ni borran la respuesta de la pantalla.
- Al recargar, no se dice nada.

El subtítulo (`ReplyCaption`) se desplaza solo, en proporción al `progress`, salvo que el usuario lo haya movido o tenga el cursor o el foco encima; con movimiento reducido salta. Se desvanece 20 s después de que termina la voz, o, sin voz, `clamp(20 s, 60 ms × caracteres, 90 s)` desde que se muestra (D-119); el tiempo no corre con el cursor o el foco encima ni mientras graba, prepara o habla. Los errores y el aviso de voz no disponible no se desvanecen.

## Seguridad y resiliencia

- Nunca se registran ni se guardan el audio, la transcripción ni la respuesta (ni en consola, ni en `localStorage`, ni en artefactos de Playwright). El texto se muestra como texto plano.
- Cualquier fallo de voz deja Jarvis en texto. Al desmontar se liberan el micrófono, el audio, los temporizadores y las peticiones (también con StrictMode).

## Cómo probar

Desde `frontend/` (todo con motores y audio falsos):

```powershell
npx vitest run src/voice
npx vitest run src/components/MicButton.test.tsx src/components/ReplyCaption.test.tsx src/components/captionFade.test.ts src/components/Dashboard.test.tsx
```

Punto a punto, con el backend en modo falso (FakeSTT y FakeTTS) y Chromium con micrófono falso, en `e2e/voice.spec.ts` y `e2e/voice-answer.spec.ts`:

```powershell
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 6
```

Lo que no cubren las pruebas: el audio real del navegador (`audio.ts` se prueba solo en lo que no toca el hardware) y la voz de Kokoro y Whisper; eso es la evaluación manual del backend.
