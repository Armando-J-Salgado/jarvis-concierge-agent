# Fase 6 — Voz y esfera · Plan de implementación

Fecha: 2026-12-23 · Estado: cerrada (PR #71 a `master`, 2026-12-28) · Plan general: `docs/Plans/GENERAL_PLAN.md` § Fase 6 · Diseño: § 4 (voz) y § 6 (esfera, micrófono, subtítulo) · Decisiones: D-001 a D-098 y D-099 a D-105 (este plan)

**Objetivo de la fase:** que Jarvis se opere principalmente por voz.

**Lo que entra en la fase:**
- **Oír:** Whisper local transcribe lo que dices.
- **Hablar:** Kokoro local responde con voz y subtítulos.
- **Esfera 3D:** reemplaza a la provisional y muestra cuatro estados: reposo, escuchando, pensando y hablando.

**Terminada cuando** (del plan general):

1. Una orden hablada recorre la misma ruta que la de texto, y Jarvis responde con voz y subtítulos.
2. La esfera muestra los cuatro estados.
3. La latencia de punta a punta y el disco usado por los modelos quedan medidos y registrados en `DECISIONS.md`.

---

## 1. Contexto

### 1.1 Respuestas del usuario (grilling del 2026-12-23)

- **Limpieza del rezago (D-099):** pasa a después de la fase 7, antes de lo avanzado (fase 8). Reemplaza el momento fijado en D-094.
- **Voz siempre (D-100):**
  - toda respuesta se dice en voz alta, también las de órdenes escritas, y hay un botón de silencio;
  - el resumen diario se lee en voz alta al terminar, se puede detener y su subtítulo avanza con la voz.
- **Referencias visuales (D-101):** las cuatro que dio el usuario.
  - **La principal** (`jarvis-ai-orb-web-animation`, licencia MIT, Three.js), de donde se toma la estructura:
    - una esfera de partículas sobre una distribución de Fibonacci;
    - un núcleo brillante con efecto Fresnel;
    - anillos punteados que giran;
    - filamentos entre puntos;
    - brillo aditivo;
    - transiciones suaves entre estados.
  - **Partículas en órbita** (CodePen "Particle Orb"): partículas que giran alrededor de la esfera.
  - **Esfera densa que se aparta del cursor** (Scrollhaus "Particle Sphere Repel").
  - **Ondas del micrófono** (CodeShack "AI Voice Command Ripple"): anillos que nacen en el borde y se expanden apagándose mientras escucha. La esfera además se expande con el volumen de la voz.
  - La esfera es **original**: código propio inspirado en las cuatro, sin copiar código y sin la representación de J.A.R.V.I.S. de Marvel (diseño § 6).
**URLs de las referencias (D-101):**

| Referencia | URL | Qué se toma |
| --- | --- | --- |
| Principal: `jarvis-ai-orb-web-animation` (MIT) | https://cyber1443.github.io/jarvis-ai-orb-web-animation/ (código en https://github.com/cyber1443/jarvis-ai-orb-web-animation) | La estructura completa de la esfera y sus estados |
| "Particle Orb CSS" (CodePen) | https://codepen.io/natewiley/pen/GgONKy/ | Partículas en órbita |
| "Particle Sphere Repel" (Scrollhaus) | https://scrollhaus.ai/templates/3d/particle-sphere/ | Esfera densa y apartamiento del cursor |
| "AI Voice Command Ripple" (CodeShack) | https://codeshack.io/ai-voice-command-ripple-canvas-js/ | Ondas al escuchar |

Notas de lo observado:
- **Principal:** Three.js con `ShaderMaterial`, puntos de Fibonacci (660, 460 o 165 según el tamaño), núcleo Fresnel `pow(1 - dot(N,V), 2.35)`, halo con un sprite de gradiente radial, `AdditiveBlending`, lerp de 0.08 por cuadro hacia el destino del estado y `dt` limitado a 0.05 s.
- **Ondas de CodeShack:** Canvas 2D. Cada 120 ms nace un anillo en el borde del botón con velocidad aleatoria de 3 a 5 px por cuadro; `alpha` baja 0.015 por cuadro y el anillo se dibuja con `lineWidth` 3.

- **Colores (D-102):**
  - por defecto, **verde neón con aqua**;
  - configurables desde un selector en el dashboard con dos colores (principal y secundario) y algunos presets;
  - se guardan en la PC y se aplican al instante.
- **Cursor (D-103):** las partículas se apartan de forma sutil al pasar el cursor. El clic al centro sigue siendo el micrófono.

### 1.2 Lo que ya está resuelto

- **STT:** `faster-whisper` `small` (int8, CPU, `beam_size=1`), `language="en"`. Medido en el spike, ~2.3 s por orden corta (D-035, D-051).
- **TTS:** `kokoro-onnx` con la voz `am_liam`, `lang="en-us"`, configurable (D-051). La síntesis va a ~0.48× del tiempo real.
- **Modelos:** en `models/whisper-small/` y `models/kokoro/`, fuera de Git (D-025). Ocupan 0.84 GB.
- **Micrófono** (diseño § 6):
  - está al centro de la esfera;
  - un clic empieza a escuchar;
  - otro clic, `Espacio` o `Enter` envía;
  - ⓧ cancela.
- **Ya existen:**
  - `frontend/src/components/Sphere.tsx` (2D, provisional) y el subtítulo bajo la esfera;
  - los estados de la orden por WebSocket (`queued`, `thinking`, `acting`, `text`, `done`).

---

## 2. Decisiones

### 2.1 Del usuario

- **D-099:** la limpieza del rezago va después de la fase 7.
- **D-100:** la voz habla siempre, con silencio, y el resumen diario se lee en voz alta.
- **D-101:** referencias de la esfera, que es original.
- **D-102:** colores verde neón y aqua, con selector en el dashboard.
- **D-103:** reacción sutil al cursor.

### 2.2 Propuestas del Orchestrator (se aprueban con este plan)

- **D-104 · Ruta de la voz.**
  - **Oír:**
    1. El navegador graba con `getUserMedia` y un `AudioWorklet`, en mono a 16 kHz, con un tope de 30 s.
    2. Al enviar, manda el audio a `POST /voice/transcribe` (WAV, con token).
    3. El backend transcribe con Whisper en un hilo aparte y devuelve el texto.
    4. El texto entra **por la misma ruta que una orden escrita** (la misma cola y los mismos filtros).
    5. El audio no se guarda nunca y ni el audio ni el texto van a los logs.
  - **Hablar:**
    1. Cada respuesta final de Jarvis se parte en frases.
    2. El navegador pide cada frase a `POST /voice/speak` (texto → WAV con Kokoro) y las reproduce en orden mientras pide la siguiente, para no esperar el texto entero.
    3. Un `AnalyserNode` de Web Audio da la amplitud que mueve la esfera en "hablando".
    4. El subtítulo muestra la frase que suena.
  - **Modelos:** se cargan una vez al arrancar, en segundo plano. Mientras cargan, el micrófono dice "Voice loading…". Sin modelos (carpeta vacía), Jarvis sigue funcionando en texto y lo avisa.
  - **Configuración:** archivo `voz.yaml` (ejemplo en `config/examples/`), con `voice: am_liam`, `speed` y `stt_model: small`.
  - **Pruebas:** usan motores falsos (`FakeSTT` y `FakeTTS`). Los modelos reales solo se usan en el smoke y en la medición.
  - **`small.en`:** se evalúa en la feature 1 con el script del spike. Se adopta solo si transcribe igual o mejor y más rápido; si no, se queda `small`.
- **D-105 · La esfera 3D.**
  - **Tecnología:** `three` con `@react-three/fiber`, como pide el plan general. Las dependencias nuevas pasan Trivy.
  - **Elementos:**
    - partículas sobre una esfera de Fibonacci (unas 2 500 en calidad normal y 1 000 en calidad baja, según el equipo);
    - núcleo con efecto Fresnel;
    - 3 o 4 anillos punteados;
    - unas 40 partículas en órbita;
    - filamentos;
    - todo con brillo aditivo.
  - **Estados**, con transición suave (lerp por cuadro):
    - **reposo:** giro lento y respiración leve;
    - **escuchando:** la esfera se expande con el volumen del micrófono y nacen ondas desde su borde;
    - **pensando:** giro más rápido y pulso; cubre `queued`, `thinking` y `acting`;
    - **hablando:** las partículas vibran y el brillo sube con la amplitud del audio.
  - **Cursor:** apartamiento sutil en el shader, con un radio y una fuerza pequeños.
  - **Colores:** los dos colores del selector generan la paleta (núcleo, principal y secundario), que se guarda en `localStorage`.
  - **Respaldos:**
    - con `prefers-reduced-motion`, la esfera queda casi quieta (sin ondas ni vibración) y los estados se notan por el color y el brillo;
    - sin WebGL, se usa la esfera 2D actual con la misma paleta.
  - **Rendimiento:** se pausa con la pestaña oculta, con un tope de 60 fps y la DPR limitada a 2.

---

## 3. Features de la fase y orden

| # | Feature | Quién | Depende de |
| --- | --- | --- | --- |
| 1 | Voz en el backend: carga de modelos, `POST /voice/transcribe`, `POST /voice/speak`, `voz.yaml`, estado de la voz, evaluación de `small.en` | Coder | — |
| 2 | Esfera 3D: los cuatro estados, ondas, cursor, selector de colores, respaldos | Coder | — (va después de 1: un Coder a la vez) |
| 3 | Micrófono y voz en el dashboard: grabar, enviar o cancelar, transcribir y ordenar, hablar por frases con subtítulo, silencio, resumen en voz alta, e2e | Coder | 1 y 2 |
| 4 | Cierre: medición de latencia y disco, Reviewer, PR a `master` | Orchestrator + Reviewer | 3 |

## 4. Feature 1 — Voz en el backend (Coder)

**Rama:** `feature/voz-backend`.

1. **`jarvis/voice/`**:
   - `engines.py` con los protocolos `SpeechToText` y `TextToSpeech`, las versiones reales (faster-whisper y kokoro-onnx) y las falsas;
   - `service.py`, que carga los modelos en segundo plano, guarda el estado (`loading`/`ready`/`unavailable` con su motivo) y pone un candado por motor.
2. **API:**
   - `GET /voice`: estado, voz y velocidad;
   - `POST /voice/transcribe`: WAV de 16 kHz y máx. 30 s / 1 MB, devuelve `{text}`; responde 503 si la voz no está lista y 413 si el audio es demasiado largo;
   - `POST /voice/speak`: recibe `{text}` (máx. 600 caracteres) y devuelve `audio/wav`.
   - Todo con token, como las demás rutas.
3. **`voz.yaml`** con esquema (`voice`, `speed`, `stt_model`), ejemplo en `config/examples/` y valores por defecto si falta.
4. **Dependencias:** `faster-whisper`, `kokoro-onnx` y `av<19` (D-035). Se agregan como extra opcional `voice` si eso permite que el CI no las instale; si no, se instalan normales y los tests usan los motores falsos.
5. **Evaluación de `small.en`** con el script del spike: se mide la transcripción con la misma frase y se reporta. La descarga y la decisión las hace el Orchestrator.
6. **Tests:**
   - motores falsos;
   - límites y errores (503, 413, WAV inválido);
   - el texto transcrito no va a los logs.

## 5. Feature 2 — Esfera 3D (Coder)

**Rama:** `feature/esfera-3d`.

1. `frontend/src/orb/` (con README):
   - `Orb.tsx` (Canvas de r3f), `particles.ts` (Fibonacci y semillas), `shaders.ts`, `states.ts` (destinos por estado y lerp), `palette.ts` (dos colores → paleta y presets) y `ripples.ts`.
   - Funciones puras con tests de Vitest: Fibonacci, interpolación, paleta y ciclo de vida de las ondas.
2. **Entradas del componente:**
   - `state` (`idle`, `listening`, `thinking` o `speaking`);
   - `getLevel` (función que devuelve de 0 a 1: volumen del micrófono al escuchar o amplitud del audio al hablar; se lee por cuadro para no volver a renderizar React 60 veces por segundo);
   - `palette`;
   - `center`, el hueco del centro donde la feature 3 pone el botón del micrófono (hasta entonces no se muestra un botón sin función).
3. El **selector de colores** abre un panel pequeño junto a la esfera, con principal, secundario y presets ("Neon green + aqua" por defecto, "Cyan", "Violet" y "Amber"). Se guarda en `localStorage` y se aplica al instante.
4. Los **respaldos** de reduced-motion y de falta de WebGL, con tests.
5. **E2E:** la esfera aparece, cambia de estado con una orden de FakeBrain y el selector cambia el color.
6. **Accesibilidad:**
   - el canvas tiene `aria-hidden`;
   - el estado se anuncia en texto (`aria-live`);
   - el botón del micrófono es un botón real con nombre (llega con la feature 3).
7. **Botones y paneles (D-106):** segundo encargo de la misma rama. Un componente de botón compartido, el encabezado de los paneles con sus acciones, el scroll y el pie más compactos, y el acento de la UI tomado de la paleta. No cambia ningún comportamiento.
8. **Vista previa de desarrollo:** `frontend/orb-preview.html` muestra los cuatro estados con un nivel simulado. Solo la sirve Vite en desarrollo; no entra en el build.

## 6. Feature 3 — Micrófono y voz en el dashboard (Coder)

**Rama:** `feature/voz-dashboard`.

1. **Micrófono** (diseño § 6):
   - el clic al centro graba (estado "escuchando", con el volumen hacia la esfera);
   - otro clic, `Espacio` o `Enter` envía;
   - ⓧ cancela;
   - a los 30 s se envía solo.
   - Si se niega el permiso del micrófono, aparece un aviso corto y se sigue en texto.
2. **Transcribir y ordenar:** el texto transcrito aparece como la orden y se envía por la ruta normal.
3. **Hablar (D-100):**
   - toda respuesta final se reproduce frase por frase;
   - el subtítulo muestra la frase en curso;
   - el botón de silencio (que se recuerda) corta el audio y deja solo el texto;
   - una orden nueva o ⓧ detiene lo que suena.
   - El resumen diario se lee completo al terminar.
4. **E2E** con Chromium y audio falso (`--use-fake-device-for-media-stream` y `--use-file-for-fake-audio-capture`), backend con FakeSTT y FakeTTS:
   - grabar → enviar → orden → respuesta hablada (se comprueba que se pidió `/voice/speak` por frase);
   - cancelar;
   - silencio.
5. **Detalle de la voz:** D-107 (qué se dice, cuándo, turnos, subtítulo y teclado).
6. **Revisión de la UI**, en la misma rama y revisada en el navegador a 1536×674, 1920×1080 y 390 px:
   - segundo encargo: tarjetas de Actions (D-111) y TO-DOs con botones, etiquetas y deslizar (D-110);
   - tercer encargo: tipografía (D-109), barra para escribir oculta (D-112) y los arreglos de D-108.

## 7. Feature 4 — Cierre (Orchestrator + Reviewer)

1. **Medición real** con los modelos:
   - latencia de punta a punta: fin de la grabación → texto → primera frase sonando;
   - disco de `models/`.
   - Se registra en `DECISIONS.md`.
2. **Reviewer:**
   - staging y production en solo lectura, salvo lo liberado;
   - que una orden hablada haga lo mismo que la escrita;
   - inyección por voz;
   - los cuatro estados;
   - la sección "Fase 6" de `SMOKE_MANUAL.md`, con la parte que hace el usuario hablando.
3. **PR** a `master` con el OK del usuario.

## 8. Riesgos

- **Latencia:** Whisper procesa ventanas de 30 s (~2.3 s por orden corta). Se mitiga con `beam_size=1`, `small.en` si mejora y la primera frase de TTS en cuanto llega la respuesta.
- **Rendimiento de la esfera:** en un equipo modesto, WebGL con miles de partículas puede consumir. Se mitiga con la calidad automática, el tope de fps y la pausa en segundo plano.
- **Permisos del micrófono:** el navegador los pide en `http://127.0.0.1` y en `localhost` (contexto seguro). Si se niegan, Jarvis sigue en texto.
- **Inyección por voz:** el texto transcrito es una orden del usuario como cualquier otra, con los mismos filtros. Las órdenes que la voz no puede autorizar siguen el mismo flujo de confirmación.
- **CI:** los modelos no están en el CI. Todas las pruebas usan los motores falsos.

## 9. Costo estimado en cuota

| Feature | Estimado (ventana de 5 h) |
| --- | --- |
| 1 · Voz en el backend | ~15 % |
| 2 · Esfera 3D | ~20 % |
| 3 · Micrófono y voz en el dashboard | ~20 % |
| 4 · Cierre | ~15 % |

En total, alrededor de una ventana y media de 5 h.
