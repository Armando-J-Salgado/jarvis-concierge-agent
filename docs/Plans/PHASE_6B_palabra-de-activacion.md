# Palabra de activación · Plan de implementación

Fecha: 2026-12-28 · Estado: aprobado por el usuario (2026-12-28) · Va entre la fase 6 y la fase 7 · Decisiones: D-125 (del usuario) y las propuestas de § 3

**Objetivo:** decir "Hey Jarvis", soltar la orden y oír la respuesta sin tocar la PC.

**Terminada cuando:**

1. Con el interruptor encendido, "Hey Jarvis" + una orden recorre la misma ruta que el micrófono, sin ningún clic.
2. Tras la respuesta se puede seguir hablando unos segundos sin repetir la frase.
3. La prueba inicial (§ 4) cumple sus mínimos con la voz del usuario, y las medidas quedan en `DECISIONS.md`.
4. Con el interruptor apagado, el micrófono está cerrado y todo funciona como en la fase 6.

**No entra:** escuchar sin el dashboard abierto (fase 8), reconocer quién habla, entrenar un nombre nuevo.

---

## 1. Cómo se usa

1. **Encender:** un interruptor "Hey Jarvis", apagado por defecto. La elección se recuerda, igual que "Mute". Si al recargar el navegador exige un clic, el indicador lo dice.
2. **Indicador:** mientras escucha se ve siempre "Listening for 'Hey Jarvis'" junto al interruptor.
3. **Llamarlo:** al oír la frase suena un aviso corto y la esfera pasa a "escuchando". Se puede hacer una pausa o decir todo seguido: "Hey Jarvis, what's on my calendar?".
4. **Enviar:** la orden se envía sola tras 1.5 s de silencio. Si no se dice nada en 6 s, vuelve al reposo sin avisos. El tope sigue en 30 s.
5. **Seguir:** al terminar la voz de Jarvis se abren 6 s para hablar sin la frase. Solo ocurre tras una orden hecha con la palabra de activación o dentro de esa misma conversación, nunca tras una orden escrita, el resumen o un Refresh.
6. **Interrumpir:** decir "Hey Jarvis" mientras habla lo calla y lo pone a escuchar.
7. **A mano:** el clic, `Espacio`, `Enter`, `Esc` y ⓧ funcionan igual que hoy. `Esc` o ⓧ también cierran los 6 s de seguimiento.
8. **Con "Mute":** la frase funciona, sin aviso sonoro ni voz; la respuesta sale como texto.

## 2. Enfoques para detectar la frase

| Enfoque | A favor | En contra |
| --- | --- | --- |
| **A. En el servidor local (elegido)** | El motor (`onnxruntime`) y el detector de silencio (Silero, dentro de `faster-whisper`) ya están instalados. Son 3.7 MB de modelos. No cambia la seguridad de la página | El audio viaja de la página al servidor, siempre dentro de la PC |
| B. En el navegador | El audio no sale de la página hasta oír la frase | Agrega una dependencia grande de WebAssembly y obliga a relajar la CSP |
| C. Whisper todo el tiempo | Acepta cualquier nombre | Transcribe todo lo que se dice cerca y mantiene ocupado el procesador (~2.5 s por cada trozo) |

## 3. Decisiones

**Del usuario (D-125):** "Hey Jarvis", cambiable; con el dashboard abierto; unos segundos para seguir hablando.

**Propuestas del Orchestrator (se aprueban con este plan):**

- **Detector:** los modelos ONNX de openWakeWord v0.5.1 (`melspectrogram`, `embedding_model`, `hey_jarvis_v0.1`) ejecutados directamente con `onnxruntime`. No se instala el paquete `openwakeword`: su última versión es de 2024 y arrastra `scipy` y `scikit-learn`.
- **Licencia:** los modelos son CC BY-NC-SA 4.0, solo uso no comercial. No se suben al repo; se descargan a `models/wake/` con tamaño y SHA-256 verificados.
- **Cambiar el nombre:** el detector está detrás de un contrato (`WakeDetector`) y `voz.yaml` elige el archivo y el umbral. Otro nombre exige otro modelo entrenado, o un detector de frases libres (sherpa-onnx) detrás del mismo contrato.
- **Transporte:** un WebSocket propio, `/voice/listen`, con el mismo ticket de un solo uso que `/ws` (D-063) y las mismas comprobaciones de `Host` y `Origin`. La página manda PCM16 mono a 16 kHz en bloques de 80 ms; el servidor responde solo `wake`, `speech_start` y `speech_end`.
- **Los tiempos salen del audio, no del reloj de la página:** el navegador frena los temporizadores de una pestaña oculta. El silencio y los 6 s se cuentan en muestras.
- **Una sola escucha:** si se abre otra pestaña con el interruptor encendido, la nueva escucha y la anterior lo indica.
- **Inicio de la frase:** la página conserva en memoria los últimos 2 s para no perder palabras. Si la transcripción empieza por "Hey Jarvis", se quita antes de enviar la orden.

## 4. Paso 1 — Prueba inicial con la voz del usuario

Un script desechable en `tools/spikes/wake/`. No toca el producto. Decide si se sigue con este detector.

| Qué | Mínimo |
| --- | --- |
| 20 veces "Hey Jarvis" a la distancia normal, con el acento del usuario | al menos 18 detectadas |
| 30 min con conversación, música o videos en español e inglés | ninguna activación falsa |
| Jarvis hablando por los parlantes, 5 min | ninguna activación propia |
| "Hey Jarvis" mientras Jarvis habla, 10 veces | al menos 8 |
| Pestaña oculta 10 min | sin cortes de audio |
| Procesador | menos del 5 % de un núcleo |

**Resultado (2026-12-28, D-126):** el detector sirve, con el micrófono sin filtros y un umbral de 0.8. Quedan por medir 30 min de ambiente con esa configuración, en paralelo al paso 2, y por bajar el procesador (de 7 a 8 % de un núcleo).

Se registran solo las puntuaciones y los conteos, nunca el audio. Si no llega al mínimo, primero se ajusta el umbral; si sigue sin llegar, se para y se consulta al usuario antes de probar otro detector.

## 5. Paso 2 — Escucha en el servidor (Coder)

- `voice/wake.py`: contrato `WakeDetector`, `OpenWakeWordDetector` y `FakeWakeDetector`. Tras detectar, 2 s sin volver a detectar.
- `voice/endpoint.py`: inicio y fin del habla con Silero, contados en muestras.
- `api/listen_ws.py`: la ruta `/voice/listen`. Tope por mensaje y por ritmo de llegada; una sola sesión; cierre limpio si faltan modelos.
- `GET /voice` agrega `wake: ready | unavailable`. Sin los modelos, el resto de la voz sigue igual.
- **Procesador:** menos del 5 % de un núcleo, por ejemplo sin correr los modelos mientras hay silencio. Se mide con un script manual.
- `voz.yaml`: `wake.model`, `wake.threshold` (0.8), `wake.silence_ms`, `wake.follow_up_ms`.
- Script de descarga de los modelos con verificación.
- **Pruebas:** contrato con detector falso, límites, ticket usado o ausente, segunda sesión, fin de frase con señales sintéticas y logs sin contenido.

## 6. Paso 3 — Dashboard (Coder)

- `audio.ts`: un solo micrófono compartido entre la escucha continua y la grabación, sin filtros del navegador y a la frecuencia del equipo (D-126).
- `voice/wake.ts` (puro): la máquina de estados (apagado, esperando la frase, escuchando, trabajando, seguimiento).
- `useVoice.ts`: conecta esa máquina con `start`, `send` y `cancel`. La ruta de la orden no cambia.
- Interruptor e indicador, el aviso corto (Web Audio, sin archivos) y la reconexión del WebSocket.
- **Pruebas:** la máquina completa, interruptor apagado = micrófono cerrado, `Esc`, "Mute", permiso denegado, desmontaje con StrictMode y e2e con el detector falso.

## 7. Paso 4 — Cierre

Reviewer con el alcance de este plan, prueba del usuario (`SMOKE_MANUAL.md`), READMEs, `DECISIONS.md` y PR a `master` con el OK del usuario.

## 8. Privacidad y riesgos

| Riesgo | Qué se hace |
| --- | --- |
| El micrófono queda abierto | Apagado por defecto, indicador fijo y cierre real del micrófono al apagarlo |
| Audio guardado o filtrado | Solo en memoria (últimos 2 s), nunca en disco, logs ni fuera de la PC. Lo único que llega a Claude es el texto de la orden, como hoy |
| Una orden accidental, sobre todo en los 6 s de seguimiento | La orden pasa por las mismas reglas y límites de escritura que las demás; lo que se entendió se ve en pantalla. Los 6 s se pueden cambiar o poner en 0 |
| Otra persona o un video dice la frase | Se mide en la prueba inicial. No se reconoce quién habla: queda como límite aceptado |
| El acento baja los aciertos | Se mide primero, antes de construir |
