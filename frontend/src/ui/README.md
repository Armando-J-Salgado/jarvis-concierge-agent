# frontend/src/ui

Piezas visuales compartidas del dashboard (D-106): el botón, las clases de tarjetas, enlaces y encabezados de grupo, y los iconos SVG en línea. No tienen estado ni hablan con la API. Sin dependencias nuevas.

## Archivos clave

- `Button.tsx`: el botón de todo el dashboard. Props: `variant` (`primary` | `secondary` | `ghost`, por defecto `secondary`), `size` (`sm` 28 px | `md` 40 px, por defecto `sm`), `icon` (SVG decorativo antes del texto). Pasa el resto a `<button>` (incluidos `aria-*`, `disabled` y `ref`); `type="button"` por defecto.
- `classes.ts`: `CARD` (tarjeta de lista: blanco al 4 %, sin borde, 10 px de radio, blanco al 7 % al pasar el cursor), `GROUP_HEADING` (encabezado de grupo, `text-xs`, sin mayúsculas) y `LINK` (subrayado sutil, color accent al pasar el cursor).
- `icons.tsx`: `RefreshIcon` (recarga; gira con `spinning`, quieto con reduced-motion), y los de la voz: `MicIcon`, `SendIcon`, `CloseIcon` (ⓧ) y `SpeakerIcon` (con `muted`, con la barra).
- `Button.test.tsx`: variantes, `type`, `disabled`, `aria-*`, `ref` y clic.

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

## Cómo probar

Desde `frontend/`: `npx vitest run src/ui src/components/Panel.test.tsx`. Y el e2e de diseño: `powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 6` (`frontend/e2e/layout.spec.ts`).
