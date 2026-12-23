# frontend/src/orb

La esfera de Jarvis (plan fase 6 § 5, D-101 a D-105): una esfera 3D de partículas con cuatro estados y colores configurables. Si no hay WebGL, si se pierde el contexto o si la escena falla, se muestra la esfera 2D (`src/components/Sphere.tsx`) con la misma paleta.

## Propósito y uso

`Orb` se usa en el dashboard (`src/components/Dashboard.tsx`, sección central):

```tsx
<Orb state={orbState} palette={palette} className="flex-1" />
```

- `state`: `idle`, `listening`, `thinking` o `speaking`. `orbStateFromStatus` convierte el estado del dashboard (`queued`, `thinking` y `acting` piensan; el resto, reposo).
- `palette`: dos colores `#rrggbb` (`primary`, `secondary`). Lo guarda `usePalette()`.
- `getLevel?`: función que devuelve 0 a 1 (volumen del micrófono o amplitud del audio). Se lee en cada cuadro; React no se vuelve a renderizar por ella. Fuera de rango o NaN: se limita a [0, 1] o vale 0.
- `center?`: hueco centrado sobre el núcleo. Hoy el dashboard no pasa nada; la feature 3 pone ahí el botón del micrófono.
- `forceReduced?`, `forceFallback?`: solo para la vista previa.

El contenedor lleva `data-state` y `data-renderer="3d" | "2d"`. El canvas va con `aria-hidden`; un texto oculto con `aria-live="polite"` dice "Jarvis is idle", "listening", "thinking" o "speaking".

## Archivos

| Archivo | Qué hace |
| --- | --- |
| `Orb.tsx` | Elige 3D o 2D, carga la escena con `React.lazy` (chunk aparte), error boundary, anuncio del estado, hueco `center`. |
| `OrbScene.tsx` | Canvas de r3f: `frameloop="demand"`, DPR 1 a 2, cámara fov 45 en z 3.75 (más lejos si el aspecto es < 1), bucle propio de `requestAnimationFrame` (máximo 60 cuadros por segundo, 15 en reduced motion, pausa con `document.hidden`), calidad y pérdida de contexto. |
| `rig.ts` | Los objetos de three.js (partículas, anillos, órbita, filamentos, núcleo, halo, ondas). Se crean una vez por calidad; por cuadro solo cambian uniforms y transformaciones. Libera geometrías y materiales. |
| `shaders.ts` | El GLSL propio: partículas con profundidad y apartamiento del cursor, núcleo Fresnel, halo, anillos con guiones por ángulo, órbita y estelas, filamentos titilantes, ondas. |
| `simulation.ts` | Un cuadro de la animación como datos puros: transición de estados, fases acumuladas, nivel suavizado, cursor, ondas y los valores de cada cuadro. |
| `states.ts` | Los estados y sus destinos (tabla de § 5), `targetFor` (reduced motion), `approach` (`1 - exp(-5 dt)`), `clampLevel`, `clampDt` (0.05 s), `smoothLevel` (subida 18, bajada 7). |
| `particles.ts` | Fibonacci sobre la esfera con semilla fija (sin `Math.random`), semillas por partícula, órbitas y filamentos. |
| `ripples.ts` | Ondas del micrófono: nacen en el borde solo al escuchar, máximo 12, se apagan antes de radio 1.5. |
| `quality.ts` | Calidad inicial (baja con 4 hilos o menos o con renderer por software: SwiftShader, llvmpipe, Microsoft Basic Render) y `FrameWatch` (baja una vez si los primeros 90 cuadros pasan de 24 ms en media). |
| `palette.ts` | `PRESETS`, `derivePalette` (núcleo al 80 % con blanco; acento aclarado hasta 4.5:1 sobre `#0b1220`), `loadPalette` / `savePalette` (`localStorage`, clave `jarvis.orb.palette`, nunca lanza), `applyPaletteVars` (variables CSS de `:root`) y `usePalette`. |
| `OrbColors.tsx` | Botón "Orb colors" y su panel (`role="dialog"`): dos selectores de color, cuatro presets con `aria-pressed`. Escape y el clic fuera lo cierran; con Escape el foco vuelve al botón. |
| `PreviewView.tsx`, `preview.tsx` | La vista previa de desarrollo (ver abajo). |
| `*.test.ts(x)` | Pruebas de Vitest de todo lo anterior, sin WebGL. |

La esfera 2D es `src/components/Sphere.tsx`: recibe `state` y `palette`, y mantiene reduced motion con framer-motion. Su rol `img` con nombre "Jarvis is <estado>" es el que comprueban las pruebas del proveedor.

## Estados

| Estado | Lo que se ve |
| --- | --- |
| `idle` | Giro lento, respiración leve. |
| `listening` | La esfera se expande con el volumen y nacen ondas desde el borde (solo aquí). |
| `thinking` | Gira más rápido, pulsa a 1.6 Hz y los anillos aceleran. |
| `speaking` | Vibra y brilla con la amplitud del audio. |

Las transiciones son suaves y todas las fases se acumulan: cambiar de estado no hace saltar nada.

## Reduced motion

Giro y anillos a una décima, sin respiración, pulso, vibración, ondas ni reacción al cursor, y 15 cuadros por segundo. Los estados se distinguen por brillo, filamentos y tamaño del núcleo. Sigue el ajuste del sistema (`prefers-reduced-motion`).

## Vista previa de desarrollo

Con el dashboard en desarrollo (`npm run dev` desde `frontend/`, y el backend o no, da igual) abrir:

- `http://localhost:5173/orb-preview.html` (los cuatro estados con un nivel simulado);
- parámetros: `?state=<idle|listening|thinking|speaking>`, `&level=<0..1>` (sin `level` se simula), `&preset=<índice 0..3>`, `&motion=reduced`, `&fallback=1` (esfera 2D).

Solo la sirve Vite en desarrollo: no entra en el build (`npm run build`), porque `vite.config.ts` solo construye `index.html`.

## Cómo probar

Desde `frontend/`, solo las pruebas de la esfera:

```powershell
npx vitest run src/orb src/components/Sphere
```

Todo el frontend: `npx eslint .`, `npx tsc --noEmit`, `npx vitest run`, `npm run build`. El e2e de la fase 6 (`e2e/orb.spec.ts`, con FakeBrain):

```powershell
powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 6
```

Los tests no usan WebGL: en jsdom no existe, y la escena 3D se prueba en el navegador con el e2e. Para ver la escena 3D en el navegador de desarrollo, usar la vista previa.
