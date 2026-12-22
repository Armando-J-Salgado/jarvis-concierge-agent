# frontend/src/links

Enlaces externos seguros del dashboard (fase 3, D-069).

- `safeUrl.ts`: `safeHref(raw)` devuelve la URL si es `http:` o `https:` (con `new URL`) y `null` en cualquier otro caso. Los componentes que muestran un enlace de Meet, de un evento o de un titular lo usan: con `null` muestran el texto sin enlace.

Los enlaces externos llevan `target="_blank"` y `rel="noopener noreferrer"`. Nunca se usa `dangerouslySetInnerHTML`.

Cómo probar (desde `frontend/`): `npx vitest run src/links`.
