# frontend/src/ui

Piezas visuales compartidas del dashboard (D-106): el botón, las clases de tarjetas, enlaces y encabezados de grupo, y los iconos SVG en línea. No tienen estado ni hablan con la API. Sin dependencias nuevas.

## Archivos clave

- `Button.tsx`: el botón de todo el dashboard. Props: `variant` (`primary` | `secondary` | `ghost`, por defecto `secondary`), `size` (`sm` 28 px | `md` 40 px, por defecto `sm`), `icon` (SVG decorativo antes del texto). Pasa el resto a `<button>` (incluidos `aria-*`, `disabled` y `ref`); `type="button"` por defecto.
- `classes.ts`: `CARD` (tarjeta de lista: blanco al 4 %, sin borde, 10 px de radio, blanco al 7 % al pasar el cursor), `GROUP_HEADING` (encabezado de grupo, `text-xs`, sin mayúsculas) y `LINK` (subrayado sutil, color accent al pasar el cursor).
- `Tag.tsx`: la etiqueta corta de todo el dashboard. Props: `tone` (`neutral` | `info` | `success` | `warning` | `danger`, por defecto `neutral`) y el texto. Va en un `<span>` y puede haber varias en una fila.
- `icons.tsx`: `RefreshIcon` (recarga; gira con `spinning`, quieto con reduced-motion), `KeyboardIcon` (Type an order), y los de la voz: `MicIcon`, `SendIcon`, `CloseIcon` (ⓧ) y `SpeakerIcon` (con `muted`, con la barra). Los de los TO-DOs: `CheckIcon` (terminar), `PlayIcon` (comenzar) y `PauseIcon` (pausar), que pinta el fondo del gesto de deslizar.
- `Button.test.tsx`: variantes, `type`, `disabled`, `aria-*`, `ref` y clic.
- `Tag.test.tsx`: la forma de la etiqueta, el color de cada tono y el texto como texto plano.

## Cuándo usar cada variante

- `primary`: solo la acción principal de un grupo: Send, Accept, Approve y Execute. Una por grupo.
- `secondary` (por defecto): el resto de acciones: Refresh, Sync, Undo, Keep, Reject, Inbox cleanup, Daily summary, Start.
- `ghost`: controles discretos sin borde: Keep all, Orb colors, View summary, la paginación.

Todas: esquinas de 8 px, cambio de color de 150 ms (sin movimiento con reduced-motion), anillo de foco de 2 px en accent con 2 px de separación, `active:` un poco más oscuro, deshabilitado al 45 % de opacidad y sin efecto al pasar el cursor, y 44 px de alto en pantallas táctiles (`pointer: coarse`).

## Variables de color

- `--jv-primary`, `--jv-secondary`, `--jv-accent` están en `:root` (`src/index.css`). `src/orb/palette.ts` las cambia al vuelo con el color elegido (D-102).
- `--color-accent` (en `@theme inline` de `src/index.css`) expone `--jv-accent` a Tailwind: `bg-accent`, `ring-accent`, `text-accent`.
- La transparencia de accent se escribe con `color-mix(in oklab, var(--jv-accent) N%, transparent)`.
- Los colores con significado no siguen la paleta: ámbar para avisos, rosa para errores, verde/ámbar/rosa de la cuota.

## Cuándo usar cada familia de letra

Dos familias (D-109), ambas servidas desde la PC con `@fontsource` (la CSP no deja salir ninguna fuente):

- `font-display` (Saira): el nombre "Jarvis" (el `h1`), los títulos de los paneles y de las vistas (`h2` y los `h3` de las secciones de "Summary" e "Inbox cleanup"), y lo que dice Jarvis: la frase que suena y la respuesta en el subtítulo.
- `font-sans` (IBM Plex Sans): todo lo demás, el valor por defecto del cuerpo: textos de los paneles, listas, botones, etiquetas, avisos y la hora de grabación.
- Los números que cambian (el reloj de grabación, la cuota) llevan `tabular-nums`, para que no se muevan al cambiar.

Los pesos que se cargan son 400, 500 y 600 de IBM Plex Sans y 500 y 600 de Saira, solo los subconjuntos `latin` y `latin-ext`, con `font-display: swap`.

## Cuándo usar `Tag` y cada tono

`Tag` es una etiqueta corta que dice un estado o un tipo, nunca una frase ni un botón. Usa el tono que dice qué significa, no el que queda bonito (D-106):

- `neutral` (blanco al 10 %): el tipo o la acción que hizo Jarvis: "Doubtful email" una vez respondido, "Proposal" ya decidida, "Mail", "Calendar", "Notion", "News", "Jarvis", el verbo de un correo ("Moved to trash").
- `info` (cian): un estado en curso: "In progress".
- `success` (esmeralda): un estado terminado: "Finished".
- `warning` (ámbar): algo que espera a alguien: "Doubtful email" y "Proposal" mientras esperan tu decisión, "To sync" (un cambio que no subió a Notion).
- `danger` (rosa): un problema con la fecha: "Overdue".

Las etiquetas de una tarjeta pueden ser varias a la vez (un TO-DO vencido, en curso y sin sincronizar lleva tres). Las de un estado llevan el mismo formato en todo el dashboard.

## Cómo probar

Desde `frontend/`: `npx vitest run src/ui src/components/Panel.test.tsx`. Y el e2e de diseño: `powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 6` (`frontend/e2e/layout.spec.ts`).
