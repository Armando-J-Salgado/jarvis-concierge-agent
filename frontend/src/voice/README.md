# frontend/src/voice

La voz del dashboard (plan fase 6, feature 3; D-100, D-103, D-104, D-107): el micrófono al centro de la esfera graba una orden, la transcribe con el backend y la envía por la ruta normal (`POST /command`); la respuesta se dice en voz alta frase por frase mientras el subtítulo muestra la frase que suena. Sin dependencias nuevas: Web Audio y `fetch`.

## Archivos clave

- `text.ts` (puro): `speakable(text)` quita Markdown, enlaces (se dicen como su texto), URLs (`link`) y caracteres de control. `createSentenceFeed()` acumula los deltas del texto y devuelve frases completas (`push`), y lo que queda al final (`flush`). `MAX_SPOKEN = 240`: las frases más largas se parten en una coma, un espacio o el límite. Las abreviaturas (`Mr.`, `e.g.`…) y `10 a.m. tomorrow` no cortan.
- `wav.ts` (puro): `encodeWav(samples, rate)`, PCM16 mono con cabecera de 44 bytes; recorta a [-1, 1].
- `errors.ts`: `AudioDecodeError`, el WAV que el navegador no puede decodificar (el `Speaker` salta esa frase).
- `audio.ts` (navegador): `createVoiceAudio()`, con un solo `AudioContext` creado al primer uso. `startCapture` pide el micrófono (`channelCount: 1`, sin eco ni ruido), lo envía por `capture-worklet.js` y lo remuestrea a 16 kHz al parar (`OfflineAudioContext`, máx. 30 s). `play` reproduce un WAV y resuelve al terminar o al abortar. `level()` es el RMS 0..1 del micrófono o del sonido, sin crear objetos por cuadro. `unlock()` reanuda el contexto y espera 250 ms como máximo.
- `capture-worklet.js`: el AudioWorklet que pasa los bloques del micrófono a la página. Se importa con `?url&no-inline`: Vite lo deja como archivo en `dist/assets/` (la CSP es `default-src 'self'`, sin `blob:` ni `data:`).
- `speaker.ts` (sin React): `createSpeaker({speak, audio, accepting, onSentence, onNotice})` → `handle(event)`, `stop()`, `dispose()`. Pide la frase siguiente por adelantado (como mucho una suena y una se pide), vacía lo pendiente con `done`/`error` del mismo `command_id`, `idle`, o `thinking`/`acting` de otro, y descarta las respuestas que el usuario corta. Un `ApiError` 400/500 o un WAV que no decodifica salta la frase; cualquier otro error hace `stop()` y un aviso.
- `keys.ts` (puro): `voiceKeyAction`: Space o Enter envían mientras se graba; Escape cancela (grabando) o calla (hablando). Se ignora con `event.repeat`, con un `[role="dialog"]` abierto, o con el foco en un campo, un enlace u otro botón (Escape sí vale desde un botón).
- `useVoice.ts`: el hook del dashboard. `phase` (`idle | starting | listening | transcribing`), `sentence`, `notice`, `seconds`, `muted` (en `localStorage`, clave `jarvis.voice.muted`), `available` (de `GET /voice`; si dice `loading` vuelve a preguntar cada 2 s), `getLevel`, y las acciones `start`, `send`, `cancel`, `stopSpeaking`, `toggleMuted`. Envía solo a los 30 s. Un cambio de `ordersSent` corta lo que suena. Los avisos (micrófono, transcripción, voz apagada) van en inglés, como la UI (D-051).

Los componentes que lo usan están en `src/components/`: `MicButton.tsx` (el micrófono y ⓧ), `ReplyCaption.tsx` (el subtítulo de altura fija) y `VoiceToggle.tsx` (silencio).

## Qué se dice y cuándo (D-107)

- Solo lo que llega en vivo por los eventos `text`. Nunca lo recuperado al recargar, ni los errores ni los avisos.
- Dos respuestas seguidas suenan en orden. Una orden nueva (hablada, escrita o el resumen), ⓧ, Escape o el silencio cortan lo que suena; lo cortado no se retoma.
- Un trabajo de fondo (Refresh, triage) no corta la voz ni borra la respuesta de la pantalla.
- Al recargar, no se dice nada.

## Seguridad y resiliencia

- Nunca se registran ni se guardan el audio, la transcripción ni la respuesta (ni en consola, ni en `localStorage`, ni en artefactos de Playwright). El texto se muestra como texto plano.
- Cualquier fallo de voz deja Jarvis en texto. Al desmontar se liberan el micrófono, el audio, los temporizadores y los listeners (también con StrictMode).

## Cómo probar

Desde `frontend/` (todo con motores y audio falsos):

```powershell
npx vitest run src/voice
npx vitest run src/components/MicButton.test.tsx src/components/ReplyCaption.test.tsx src/components/VoiceToggle.test.tsx src/components/Dashboard.test.tsx
```

Punto a punto, con el backend en modo falso (FakeSTT y FakeTTS) y Chromium con micrófono falso:

```powershell
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 6   # incluye e2e/voice.spec.ts
```

Lo que no cubren las pruebas: el audio real del navegador (`audio.ts` se prueba solo en lo que no toca el hardware) y la voz de Kokoro y Whisper; eso es la evaluación manual del backend.
