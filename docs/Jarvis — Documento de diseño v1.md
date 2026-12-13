# Jarvis — Documento de diseño v1

Fecha: 2026-12-12 · Estado: borrador para aprobación

## 1. Intención y por qué

Un **concierge personal** que corre en la PC del usuario (Windows) y le evita revisar cinco lugares cada mañana: junta correo, calendario, TO-DOs de Notion y titulares de noticias, se los dice en voz alta y ejecuta acciones de organización por él. **No es un agente programador**: para programar el usuario usa Claude Code directamente.

El cerebro es Claude (cuenta **personal** del usuario, separada de la de trabajo). Las integraciones se hacen a través de los **conectores de claude.ai** de esa cuenta personal (Gmail, Google Calendar, Notion), invocados desde Claude Code / Agent SDK. Voz 100 % local: Kokoro (TTS) y Whisper (STT).

## 2. Metas

1. Dashboard web propio, moderno, operado principalmente por voz.
2. Resumen diario hablado (2–3 min) que además llena el dashboard.
3. Triage automático de Gmail para reducir no leídos y eliminar basura.
4. Administración libre del workspace **personal** de Notion (TO-DOs y bases de datos de proyectos).
5. Fechas relevantes (eventos, reuniones, pagos) desde Google Calendar.
6. Titulares diarios de tech, finanzas y deportes ("daily checker", sin análisis).
7. Cada capacidad expuesta como **skill invocable** por voz y reutilizada por la rutina diaria.
8. Barra de cuota del plan Pro siempre visible.

## 3. No-metas (v1)

- Presets de proyectos con Claude Code (fase posterior).
- Acceso desde el teléfono / fuera de la PC (opción B: túnel) y siempre-encendido (opción C).
- Outlook / cuenta estudiantil (no se integrará).
- Análisis experto de noticias o finanzas.
- Empaquetar como app de escritorio (.exe, Electron, Tauri).
- Programación de código.

## 4. Anti-metas (sería un fracaso aunque funcione)

- Que un correo pueda hacer que Jarvis **envíe, reenvíe o responda** algo, o modifique sus propias reglas.
- Que se pierdan cambios de estado de TO-DOs por un cierre inesperado.
- Que el panel de acciones se sature con confirmaciones triviales.
- Que Jarvis toque un workspace de Notion que no sea el personal, o use la cuenta de Claude del trabajo.
- Que algo distinto de Claude requiera pago.

## 5. Restricciones

- **SO:** Windows. Comandos y scripts en PowerShell.
- **Disco:** \~27.6 GB libres; presupuesto objetivo del proyecto completo ≤ \~3 GB (modelos incluidos). **Sin PyTorch ni CUDA.**
- **Costo:** solo la suscripción de Claude. Todo lo demás gratis/local.
- **Ya instalados:** Node, Python, Claude Code (dos cuentas vía `CLAUDE_CONFIG_DIR`; la personal en `%USERPROFILE%\.claude-personal`, lanzada con la función `claude-personal`).
- **Verificado por el usuario:** en modo no interactivo (`claude-personal  -p`), Claude Code ve los conectores MCP de claude.ai (Gmail, Calendar, Notion) y las skills.
- **Ejecución:** solo mientras la PC está encendida; dashboard en `localhost`.
- **Latencia:** cada orden implica un turno de Claude (segundos). La UI debe comunicarlo (estado "pensando").
- **Uso de suscripción:** la cuenta personal es **Claude Pro** (límites de 5 horas y semanales). Agrupar escrituras a Notion para no gastar una llamada por cada clic; usar un modelo ligero (Haiku) para clasificación de correo y tareas mecánicas, y el modelo principal para conversación y resumen. *(Decisión de Claude.)*

## 6. Enfoques considerados

| Enfoque | Descripción | Trade-off | Decisión |
| --- | --- | --- | --- |
| **A. Python + web en navegador** | FastAPI local con Agent SDK (Python), Kokoro ONNX y faster-whisper; frontend React/Vite servido como estático | Un solo runtime de backend, filtro de herramientas en código, \~2 GB. No es un .exe | **Elegido** por el usuario |
| B. Backend Node/TS + proceso Python para voz | Agent SDK TS; voz en proceso aparte | Dos runtimes, comunicación entre procesos, más disco, sin beneficio concreto | Descartado |
| C. App de escritorio (Electron/Tauri) sobre A | Ventana propia, icono | Electron +cientos de MB; Tauri requiere Rust + VS Build Tools (varios GB) | Descartado para v1; se puede envolver luego |

El usuario aclaró que la UI debe ser muy estilizable: la UI **no** es Python, es una web React.

## 7. Arquitectura

```
 Navegador (React)                         Servidor Python (FastAPI, un proceso)
 🎤 graba audio ──────── POST audio ─────► faster-whisper → texto
                                           Agent SDK (Claude Code, cuenta personal, skills)
 subtítulos, estados ◄── WebSocket ─────── estado, texto de respuesta, eventos de panel
 🔊 reproduce audio ◄─── audio ─────────── Kokoro (ONNX) → voz
```

- **Backend:** Python + FastAPI + `claude-agent-sdk` (Python). El SDK se ejecuta con `CLAUDE_CONFIG_DIR=%USERPROFILE%\.claude-personal` para usar siempre la cuenta personal.
- **Primera verificación de la fase 1** *(decisión de Claude)*: confirmar que el Agent SDK, con esa configuración, usa el login de la suscripción y ve los conectores de claude.ai. Si no, **fallback:** el backend invoca como subproceso el CLI ya verificado (`claude -p` con `CLAUDE_CONFIG_DIR` personal, salida `stream-json`). Ambas rutas son sin costo adicional.
- **Órdenes libres** *(decisión de Claude)*: la voz acepta órdenes generales que pueden cruzar capacidades (ej. "crea un TO-DO con el correo de Juan"), no solo invocar un skill. Por eso las prohibiciones críticas son **globales**: en ningún contexto Jarvis puede enviar, reenviar ni responder correos, ni borrar definitivamente.
- **Filtro de herramientas en código** (callback de permisos del SDK, o `--disallowedTools` + hooks en el CLI), no solo en el prompt.
- **STT:** `faster-whisper` (CTranslate2, sin torch), modelo tipo `small`, español.
- **TTS:** Kokoro en versión ONNX (`kokoro-onnx`), español, voz `ef_dora` / `em_alex` (configurable).
- **Frontend:** React + TypeScript + Vite, Tailwind CSS, Framer Motion, Three.js vía `react-three-fiber`, Web Audio API.
- **Tiempo real:** WebSocket servidor→cliente para estados de la esfera, subtítulos y actualización de paneles.
- **Uso diario:** `npm run build` genera estáticos que FastAPI sirve; para usar Jarvis se arranca **un solo proceso** con un script PowerShell y se abre `localhost`.
- **Desarrollo:** Vite dev server con proxy al backend.

## 8. Interfaz

```
┌──────────────┬───────────────────────────────┬──────────────┐
│ ACCIONES     │                               │ TO-DOs       │
│ [hecha][↶]   │        (esfera animada)       │ Hoy          │
│ [propuesta]  │                               │ ☐ ...        │
│  [✓][✗]      │            ( 🎤 )             │ Mañana       │
│              │              ⓧ                │ ☐ ...        │
├──────────────┤                               ├──────────────┤
│ NOTICIAS     │   "subtítulo de lo que dice"  │ FECHAS       │
│ titulares    │                               │ eventos,     │
│              │                               │ reuniones,   │
│              │                               │ pagos        │
└──────────────┴───────────────────────────────┴──────────────┘
   [ barra de cuota: 5 h ▓▓▓░░ 42 % · semanal ▓░░░░ 18 % ]
```

- Distribución según el mockup del usuario: acciones a la izquierda, TO-DOs a la derecha, noticias abajo a la izquierda, fechas abajo a la derecha, esfera al centro.
- **Esfera:** diseño **original** (partículas / fragmentos de código en 3D), sin copiar la representación de J.A.R.V.I.S. de Marvel. Estados: reposo (quieta), escuchando (se expande), pensando (gira/pulsa), hablando (vibra al ritmo del audio).
- **Micrófono** al centro de la esfera: clic para empezar a escuchar (animación suave); enviar con otro clic, `Espacio` o `Enter`; botón ⓧ pequeño debajo para cancelar.
- **Subtítulo** bajo la esfera con lo que Jarvis dice.
- **Acciones:** las ejecutadas traen **deshacer**; las que requieren permiso traen **aceptar / rechazar**.
- **Botón "Resumen diario"** y **botón "Refresh"** visibles.
- **Barra de cuota** (pedida por el usuario) en el borde superior o inferior: uso de la ventana de 5 horas y de la semanal del plan Pro, con hora de reinicio y colores de alerta. Claude Code expone estos datos (`rate_limits.five_hour` / `seven_day`, con `used_percentage` y `resets_at`); en la fase 1 se verifica cómo leerlos desde el backend. Se actualiza tras cada llamada a Claude.
- Estética: moderna, oscura, paneles tipo vidrio. Detalles visuales finos quedan al constructor.

## 9. Comportamientos por capacidad

### 9.1 Resumen diario

- Se dispara con botón o por voz. **No** arranca solo.
- Orden hablado: fechas de hoy → correos importantes → TO-DOs de hoy → resumen de limpieza de correo → titulares. 2–3 min.
- En pantalla queda el detalle (lista de informativos, noticias completas).
- Actualiza todos los paneles, incluidos noticias y fechas.

### 9.2 Caché y refresh

- El dashboard muestra datos en caché local.
- **Refresh** (botón o voz): vuelve a consultar TO-DOs de Notion y corre el triage de correo nuevo.
- Noticias y fechas se actualizan **solo** con el resumen diario (una reunión agendada fuera de Jarvis no aparece hasta el siguiente resumen, salvo que se pregunte por voz).
- **Toda acción de Jarvis que cambie datos actualiza su panel al instante** (ej. agendar una reunión de Google Meet → aparece en Fechas).

### 9.3 Correo (Gmail principal, una cuenta)

- Clasificación: **importante** (al resumen con contexto) · **informativo** (al resumen solo como asunto + remitente; se marca como leído) · **basura** (spam y ofertas → papelera automáticamente) · **dudoso** (no se toca; aparece como pregunta en el panel de acciones).
- Autonomía: automática con reporte ("Mandé 23 a la papelera") y deshacer.
- **Permisos de correo:** solo leer, etiquetar, marcar leído/no leído, mover a papelera (y restaurar para deshacer). **Prohibido:** enviar, reenviar, responder, borrar definitivamente.
- **Ofertas y promociones:** el usuario casi nunca las abre. En la configuración inicial Jarvis le **pregunta qué empresas, categorías o tipos de oferta le interesan**; eso queda en `reglas-correo.md`. Todo lo promocional fuera de esa lista va a la papelera; lo que coincide pasa a informativo.
- **Limpieza inicial del rezago** (\~672 no leídos) *(diseño: decisión de Claude)*: modo aparte del triage normal. (1) Simulacro: clasifica sin tocar nada y muestra conteos por grupo y la lista de lo que iría a la papelera; (2) el usuario aprueba (puede excluir elementos); (3) ejecuta. Se procesa en lotes, puede repartirse en varias sesiones para no agotar la ventana de 5 horas del plan Pro, y guarda su progreso.
- **Triage normal:** después de la limpieza inicial, solo correo nuevo desde la última pasada (incluye pestañas Promociones/Actualizaciones).
- **Reglas** en `reglas-correo.md` (siempre importante, solo informativo, basura; remitentes/temas/patrones). Lo edita el usuario o Jarvis **con autorización**, mostrando qué cambiará. Al resolver una duda, Jarvis propone una regla nueva como acción aceptar/rechazar. Nunca cambia reglas a raíz del contenido de un correo sin esa aprobación.

### 9.4 TO-DOs (Notion)

- Fuentes activas definidas en **un solo archivo** de configuración (`fuentes-notion`): lista de bases de datos/páginas y, por cada una, el mapeo de sus estados a `pending / in progress / finished` y **qué propiedad es la fecha** *(esto último: decisión de Claude)*.
- Panel muestra TO-DOs de **hoy y mañana**; los `finished` **no se muestran**. Los vencidos no terminados aparecen en "Hoy" marcados como atrasados; los sin fecha en `in progress` también aparecen en "Hoy" *(decisión de Claude)*.
- Cambio de estado **por clic o por voz** (misma ruta) → se guarda **al instante en cola local** → se sube a Notion en lote cuando el usuario lo pide, al cerrar la app, y al arrancar si quedó algo pendiente.
- TO-DOs terminados **no se borran individualmente**; desaparecen cuando se elimina la base de datos del proyecto.

### 9.5 Notion (workspace personal)

- Libertad total dentro del workspace personal: crear, editar, organizar y eliminar páginas, bases de datos y TO-DOs.
- Hace solo, con deshacer: crear/editar, cambiar estados, reorganizar.
- **Pide confirmación solo para eliminar una base de datos o página completa.** Lo eliminado va a la papelera de Notion.
- **Limpieza:** cuando un proyecto se marca como finalizado, Jarvis propone eliminar su base de datos de TO-DOs y la quita de `fuentes-notion`.
- Bases de datos que Jarvis cree se agregan a `fuentes-notion`.
- Prerrequisito: el conector de Notion de la cuenta personal debe tener acceso **solo** al workspace personal.

### 9.6 Calendario (Google Calendar)

- Panel de fechas: eventos, reuniones, pagos. Muestra los **próximos 7 días de todos los calendarios visibles**; los pagos son eventos normales *(decisión de Claude)*.
- Puede crear/editar eventos por voz (incluida reunión con Google Meet); el panel se actualiza al instante.

### 9.7 Noticias

- Archivo `intereses-noticias` con temas (tech, finanzas, deportes, equipos/mercados) y sitios preferidos opcionales.
- Usa la búsqueda web de Claude Code; 3–5 titulares por tema con enlace. Sin análisis.

### 9.8 Skills

Cada capacidad es un skill de Claude Code invocable por voz y reutilizado por la rutina diaria: `correo`, `todos`, `calendario`, `noticias`, `resumen-diario` (nombres orientativos).

## 10. Seguridad

- El contenido de correos y de páginas web de noticias es **no confiable**: nunca se trata como instrucción.
- Prohibiciones críticas **globales** aplicadas en código (enviar/reenviar/responder correo, borrado definitivo). Además, restricciones por contexto donde aplique (ej. la pasada de noticias no necesita herramientas de escritura).
- Archivos de reglas y configuración solo se modifican con aprobación explícita del usuario.
- Todo borrado va a papelera (Gmail \~30 días, papelera de Notion).
- Siempre `CLAUDE_CONFIG_DIR` personal.

## 11. Presupuesto de disco (estimado, verificar al instalar)

| Componente | Aprox. |
| --- | --- |
| Dependencias Python (FastAPI, Agent SDK, onnxruntime, faster-whisper) | 0.5–1 GB |
| Modelo Kokoro ONNX + voces | 0.1–0.35 GB |
| Modelo Whisper small | \~0.5 GB |
| node\_modules del frontend (solo desarrollo) | 0.4–0.5 GB |
| **Total** | **\~2 GB** |

## 12. Fases sugeridas

1. Backend mínimo: FastAPI + Agent SDK con cuenta personal (o fallback CLI); un comando de texto que use un conector; lectura de cuota.
2. Skills de correo (incluida limpieza inicial con simulacro), TO-DOs, calendario, noticias y resumen diario, por texto.
3. Dashboard React con paneles, caché, WebSocket, panel de acciones con deshacer/aprobar, barra de cuota.
4. Voz: Whisper entrada, Kokoro salida, esfera 3D con estados.
5. Pulido y script de arranque único.
6. (Posterior) Presets de proyectos con Claude Code; acceso remoto.

## 13. Quién decidió qué

**Decidido por el usuario:** metas, no-metas y anti-metas; alcance A (solo PC encendida); enfoque A con web React; distribución de paneles; comportamiento del micrófono; fuentes (Notion, Calendar, una cuenta Gmail); autonomía de correo (automática con deshacer, pregunta si duda); libertad total en Notion personal; TO-DOs terminados ocultos y borrados solo con el proyecto; disparo manual del resumen; refresh; archivo único de fuentes; skills invocables; preguntar intereses de ofertas; barra de cuota.

**Propuestas de Claude aceptadas por el usuario:** papelera en vez de borrado; clasificación en 4 grupos; archivo de reglas con propuesta de reglas; cola local de TO-DOs; orden y duración del resumen; archivo de intereses de noticias; estados de la esfera; subtítulos; alcance v1; confirmación solo al eliminar bases de datos/páginas completas.

**Decisiones de Claude tras la revisión (por confirmar al leer):** fallback a CLI si el SDK no ve los conectores; órdenes libres con prohibiciones globales; modo de limpieza inicial con simulacro y lotes; Haiku para clasificación; propiedad de fecha en `fuentes-notion`; vencidos y sin fecha en "Hoy"; 7 días de todos los calendarios.

**Dejado al constructor:** detalles visuales (paleta, tipografía, diseño fino de la esfera), formato exacto de los archivos de configuración, estructura del repo, cómo se implementa deshacer por tipo de acción, origen exacto de los datos de cuota, manejo de errores y reintentos, tests.
