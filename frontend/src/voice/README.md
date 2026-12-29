# frontend/src/voice

La voz del dashboard (plan fase 6; D-100, D-103, D-104, D-107, D-119, D-120, D-121): el micrófono al centro de la esfera graba una orden, la transcribe con el backend y la envía por la ruta normal (`POST /command`). La respuesta se dice frase por frase: cada frase aparece cuando empieza a sonar. Mientras Jarvis trabaja, una frase corta, una etiqueta bajo la esfera y un sonido suave lo muestran. Sin dependencias nuevas: Web Audio y `fetch`.

## Archivos clave

- `text.ts` (puro): `speakable(text)` quita Markdown, enlaces (se dicen como su texto), URLs (`link`) y caracteres de control. `createPieceFeed()` corta el texto que llega en **piezas**: una frase por petición, con el texto original (`shown`) que muestra el subtítulo y lo que se dice (`speak`). Una frase corta (menos de 40 caracteres) se une a la siguiente de su párrafo, sin pasar de 200; un salto de párrafo cierra la pieza (`paragraphEnd`).
- `start.ts` (puro): `mayStart(input)`, cuándo empieza a sonar la respuesta (ver abajo). `MAX_WAIT_MS = 4000`.
- `speaker.ts` (sin React): `createSpeaker({speak, audio, accepting, onState, onNotice, clock?})` → `handle(event)`, `showAll()`, `sayFirst(clip)`, `stop()`, `busy()`, `sounding()`, `dispose()`. Emite `SpeechState` = `{ phase, pieces, current, full, lagging, offerFull }`: las piezas que ya suenan (`pieces`), cuál suena (`current`), si se muestra el texto entero (`full`), si la siguiente pieza va tarde (`lagging`) y si se ofrece "Show the text" (`offerFull`).
- `phrases.ts` (puro y con caché): las frases de espera fijas, `topicOfTool(name)`, `topicOfStep(step)`, `phraseDue(input)` (cuál frase y cuándo) y `createPhraseCache(...)`, que pide cada frase al motor una a una, solo cuando no hay otra petición, y la guarda decodificada.
- `activity.ts` (puro): `activityReducer` sobre los eventos (`status`, `tool`, `text`, `done`, `error`) y el envío de una orden; `activityLabel(state, voicePreparing)` da la etiqueta; `holdLabel` la mantiene al menos 900 ms.
- `waiting.ts` (puro en el tiempo): `createWaiting({now, clip, sayFirst, pulse})` decide cuándo se dice la frase de espera y cuándo entra el sonido de espera. `silence()` lo corta hasta la próxima orden.
- `wav.ts` (puro): `encodeWav(samples, rate)`, PCM16 mono con cabecera de 44 bytes; recorta a [-1, 1].
- `errors.ts`: `AudioDecodeError`, el WAV que el navegador no puede decodificar (la pieza se salta).
- `audio.ts` (navegador): `createVoiceAudio()`, con un solo `AudioContext`. `startCapture` graba y remuestrea a 16 kHz (máx. 30 s). `decode(wav)` da el `Clip`; `now()` es el reloj del sonido; `schedule(clip, when, signal)` reproduce un clip en ese instante; `unlock()` reanuda el contexto; `level()` es el nivel del micrófono o del sonido (no incluye el sonido de espera); `pulse()` es el sonido de espera (un bucle de tres notas cortas que suben y una pausa breve, D-124, de `waitingSound.ts`, sin archivos y sin pasar por el analizador).
- `capture-worklet.js`: el AudioWorklet que pasa los bloques del micrófono a la página (`?url&no-inline`; la CSP es `default-src 'self'`).
- `keys.ts` (puro): `voiceKeyAction`: Space o Enter envían mientras se graba; Escape cancela (grabando) o calla (preparando o hablando).
- `useVoice.ts`: el hook del dashboard. Expone `phase`, `speech`, `label` (la etiqueta ya retenida), `notice`, `seconds`, `muted` (en `localStorage`, clave `jarvis.voice.muted`), `available`, `getLevel`, y las acciones `start`, `send`, `cancel`, `stopSpeaking`, `showAllText`, `toggleMuted`.
- `useActivityLabel.ts`: el hook que retiene la etiqueta 900 ms.
- `events` (`src/events/schema.ts`): el `status` puede traer `step` (`calendar`, `mail`, `todos`, `news`, `writing`); un valor que no se conoce se acepta y no cambia la etiqueta.

Los componentes que lo usan están en `src/components/`: `MicButton.tsx` (el micrófono y ⓧ), `ActivityLabel.tsx` (la etiqueta bajo la esfera), `ReplyCaption.tsx` (el subtítulo de altura fija, con el desvanecimiento de `captionFade.ts`) y `VoiceToggle.tsx` (silencio).

## Cuándo empieza a sonar (D-120)

Las piezas se piden una a una, en orden (el motor tiene un candado). La respuesta empieza cuando `mayStart` lo permite:

- La primera pieza está lista, y lo ya generado alcanza para que el resto llegue a tiempo: el texto pendiente × segundos por carácter medidos × 1.3 ≤ segundos de audio listos. Si no hay texto pendiente, empieza enseguida.
- En todo caso, empieza como máximo 4 s después de tener lista la primera pieza.
- Las piezas se programan una tras otra en el reloj del sonido, con una pausa de 0.2 s entre piezas y de 0.7 s entre párrafos (y al final de cada respuesta). Si falta una pieza, el sonido se detiene y sigue en cuanto llega.
- Si la voz no puede empezar (el navegador bloquea el sonido), el texto se muestra entero y se avisa.

## Qué se ve y cuándo

- **Subtítulo tipo letra:** cada pieza aparece cuando empieza a sonar. La que suena va clara; las anteriores, en gris. Sigue la pieza que suena, salvo si el usuario movió el texto. Si a media respuesta la siguiente pieza va tarde más de 1 s, aparece una marca discreta de que sigue preparando.
- **Texto entero, de una vez:** en silencio, sin voz, con un fallo o un aviso del navegador, al pulsar ⓧ o `Esc`, o al pulsar "Show the text". Nunca por tiempo. El botón "Show the text" aparece tras 10 s de preparar la voz con texto ya recibido; al pulsarlo, todo el texto se ve y la voz sigue.
- **Etiqueta bajo la esfera:** "Thinking…", "Checking your calendar…", "Reading your mail…", "Looking at your to-dos…", "Looking for the news…", "Writing your summary…", "Using tools…" o "Preparing the answer…" (hay texto y la voz se prepara). Cada una se ve al menos 900 ms. Solo cambia con las órdenes que envía el usuario (y el resumen diario); un Refresh no la cambia.
- **Frase de espera (D-121):** una sola por orden, ya hecha. "Let me check your calendar.", "Let me look at your mail.", "Let me look at your to-dos.", "Let me look at the news." cuando se conoce el tema (no antes de 1.2 s); "One moment." si a los 4 s no hay tema ni texto. Si su clip no está listo, no se dice. La respuesta espera a que termine. El resumen no tiene frase de espera; su botón puede decir "Let me prepare your summary." si está en caché.
- **Sonido de espera (D-121):** entra 0.6 s después de la frase (o a los 2 s del envío si no hay frase), con fundido de 0.4 s; sale con fundido de 0.25 s justo antes de la voz. Suena solo mientras Jarvis trabaja en una orden o en el resumen, o mientras prepara la voz. Nunca con Refresh, al grabar o transcribir, en silencio, con un error, tras ⓧ/Esc, ni con la voz no disponible. Corte de seguridad: 3 min.
- **Esfera:** `thinking` mientras prepara (y 20 cuadros por segundo, ver `../orb/`), `speaking` al sonar. El sonido de espera no mueve la esfera.
- **Un trozo rechazado** (400 o 500) se salta; un WAV que no decodifica también. Otro error de generación o de sonido corta todo y avisa.
- **Dos respuestas seguidas** suenan en orden, sin hueco. Una orden nueva (hablada, escrita o el resumen), ⓧ, `Esc` o el silencio cortan lo que suena; lo cortado no se retoma.
- **Trabajos de fondo** (Refresh, triage) no cortan la voz ni borran la respuesta de la pantalla.
- Al recargar, no se dice nada.

El subtítulo se desvanece 20 s después de que termina la voz, o, sin voz, `clamp(20 s, 60 ms × caracteres, 90 s)` desde que se muestra (D-119); el tiempo no corre con el cursor o el foco encima ni mientras graba, prepara o habla.

## Seguridad y resiliencia

- Nunca se registran ni se guardan el audio, la transcripción ni la respuesta (ni en consola, ni en `localStorage`, ni en artefactos de Playwright). El texto se muestra como texto plano.
- Cualquier fallo de voz deja Jarvis en texto. Al desmontar se liberan el micrófono, el audio, el sonido de espera, los temporizadores y las peticiones (también con StrictMode).

## Palabra de activación (fase 6B, "Hey Jarvis", D-125, D-126)

Con el interruptor "Hey Jarvis" encendido (junto a Mute; apagado por defecto, guardado en `localStorage` con la clave `jarvis.voice.wake`), el micrófono queda abierto y la página manda bloques de 80 ms (PCM16, 16 kHz) por `/voice/listen`. El servidor decide cuándo hay frase, inicio y fin de la orden (eventos `wake`, `speech_start`, `speech_end`, `no_speech`); la página no mide tiempos de escucha con temporizadores.

- `wake.ts` (puro): la máquina de estados (`off`, `connecting`, `waiting`, `recording`, `following`, `sending`), los comandos que pide (`listen`, `idle`, `chime`, `silence`, `record`, `send`, `drop`) y el texto del indicador (`wakeIndicator`). Un clic de grabación ignora los eventos del servidor; un `wake` que llega justo después de un cancelar se ignora.
- `blocks.ts` (puro): el búfer de bloques. 2 s antes de la frase, 1 s antes de un inicio de habla en el seguimiento, 32 s como máximo por orden (se recortan los 30 s finales para la transcripción). `blocksBefore(source, quiet)` deja fuera lo que sonó mientras Jarvis hablaba: si la frase lo interrumpe, solo 160 ms; en el seguimiento, nada anterior al final de su voz.
- `wakeText.ts` (puro): quita "Hey Jarvis", "Hey, Jarvis", "Hi Jarvis" o "Jarvis" al principio de la orden, y también lo que se oyó justo antes de la frase (la voz de Jarvis al interrumpirlo, o el ambiente): hasta 60 caracteres.
- `chime.ts` (puro): el aviso corto al oír la frase (dos notas, menos de 150 ms, sin archivos).
- `listenSocket.ts`: el WebSocket `/voice/listen` con un ticket nuevo por intento (D-063) y reconexión de 1 s a 30 s. Cierres: `4001` (otra pestaña, no reconecta), `1013` (no disponible) y `1008` antes de abrir (rechazado) no reconectan; los demás reintentan, también `1008` con la sesión ya abierta (una pestaña que durmió manda su audio de golpe).
- `audio.ts`: `openMic(onBlock, onLost)` abre el micrófono compartido (si se desconecta, avisa con `onLost`; el indicador lo dice y se reintenta cuando aparece un dispositivo), sin filtros del navegador (`echoCancellation`, `noiseSuppression` y `autoGainControl` en `false`, D-126), a la frecuencia del equipo; `wake-worklet.js` remuestrea a 16 kHz en el AudioWorklet (parte del spike de `tools/spikes/wake/`, medido con el micrófono real). Una grabación con clic toma los bloques de ese micrófono si está abierto; con el interruptor apagado, la grabación con clic es la de siempre.
- `useWake.ts`: el hook. Mantiene el micrófono y el socket mientras el interruptor esté encendido y el servidor tenga la palabra (`GET /voice`: `wake`), ejecuta los comandos de la máquina y entrega la orden a `submitWake` de `useVoice.ts`, que la transcribe y la manda por la ruta normal (`POST /command`). Tras una orden hecha con la frase, abre el seguimiento solo cuando la respuesta terminó de sonar por sí sola (`done` y la voz quieta); un error, una orden escrita, un clic, el resumen o cortar la voz lo cancelan. Al apagar el interruptor se cierran el micrófono y el socket.
  Solo escucha si la voz está lista (`status` y `wake`). Una orden de otro tipo (escrita o el resumen) cierra la escucha abierta. "Hey Jarvis" dicho durante el seguimiento empieza la orden de nuevo.
  El seguimiento se abre cuando la voz termina: además del estado pintado, pregunta a `speaker.busy()`, porque una respuesta que llega entera termina antes de que la página la pinte. Mientras se toma una orden, una respuesta que llega se muestra pero no se habla.
- `keys.ts`: Esc cierra la escucha abierta por la frase o el seguimiento.

El interruptor y su línea de estado están en `src/components/WakeToggle.tsx`.

Tiempos y límites en el servidor (`backend/src/jarvis/api/README.md`, "Escucha de la palabra de activación"): `wake.follow_up_ms` de `voz.yaml` (6 s por defecto); 0 apaga el seguimiento.

## Cómo probar

Desde `frontend/` (todo con motores y audio falsos):

```powershell
npx vitest run src/voice
npx vitest run src/voice/wake.test.ts src/voice/useWake.test.tsx src/voice/listenSocket.test.ts src/voice/blocks.test.ts src/voice/wakeText.test.ts src/voice/chime.test.ts src/components/WakeToggle.test.tsx
npx vitest run src/components/MicButton.test.tsx src/components/ReplyCaption.test.tsx src/components/ActivityLabel.test.tsx src/components/captionFade.test.ts src/components/Dashboard.test.tsx
```

Punto a punto, con el backend en modo falso (FakeSTT, FakeTTS y el detector de la frase falso) y Chromium con micrófono falso, en `e2e/voice.spec.ts`, `e2e/voice-answer.spec.ts` y la palabra de activación en `e2e/wake.spec.ts` (su micrófono es un WAV que escribe `e2e/wakeWav.ts`):

```powershell
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 6
```

Lo que no cubren las pruebas: el audio real del navegador (`audio.ts` se prueba solo en lo que no toca el hardware, y el sonido de espera solo en su forma de llamar a Web Audio) y la voz de Kokoro y Whisper; eso es la evaluación manual del backend.
