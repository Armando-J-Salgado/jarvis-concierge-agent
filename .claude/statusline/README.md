# .claude/statusline — cuota del plan para el equipo de desarrollo

Muestra la cuota del plan (ventana de 5 h y semanal) en la statusline de Claude Code, la guarda en `.claude/state/quota.json` para que el Orchestrator la lea, y al iniciar sesión imprime el resumen de cuota y el aviso de `HANDOFF.md` (D-009, D-010, D-032).

## Archivos

| Archivo | Qué hace |
| --- | --- |
| `lib.mjs` | Funciones puras: `parseQuota`, `quotaLevel`, `isWeeklyWarning`, `toStateFile`, `formatLine`, `hasPendingHandoff`, `sessionSummary`. Aquí vive la lectura del payload |
| `quota.mjs` | Statusline (`statusLine` en `.claude/settings.json`): lee el JSON de stdin, escribe `quota.json` de forma atómica e imprime la línea |
| `session-start.mjs` | Hook `SessionStart`: imprime el resumen de cuota (marcado como viejo si tiene más de 15 min) y el aviso de handoff |
| `lib.test.mjs` | Pruebas con `node:test` de `lib.mjs` |

Las rutas se resuelven desde la ubicación del script (`import.meta.url`), no desde el `cwd`: `../state/quota.json` y `../../HANDOFF.md`.

## Payload asumido (stdin de la statusline)

```json
{
  "rate_limits": {
    "five_hour": { "used_percentage": 42, "resets_at": 1797214510 },
    "seven_day": { "used_percentage": 18, "resets_at": 1797470110 }
  }
}
```

- `used_percentage` es 0–100. Si llega `utilization` (0–1, formato del `RateLimitEvent` del SDK, D-032), `parseQuota` lo convierte a porcentaje.
- `resets_at` (o `resetsAt`) es epoch en segundos.
- `rate_limits` puede faltar o traer una sola ventana; todo lo que falte queda en `null`.
- Si el formato real difiere, se ajusta solo `readWindow` / `readUsedPct` en `lib.mjs` y se registra en `DECISIONS.md`.

## Formato de `quota.json`

Con datos:

```json
{
  "fiveHour": { "usedPct": 42, "resetsAt": 1797214510 },
  "sevenDay": { "usedPct": 18, "resetsAt": 1797470110 },
  "updatedAt": "2026-12-14T01:15:10.113Z",
  "level": "normal",
  "weeklyWarning": false
}
```

- `level` sigue D-010 sobre la ventana de 5 h: `normal` (menos de 70), `degraded` (70 a 90), `critical` (más de 90) y `unknown`.
- `weeklyWarning` es `true` cuando `sevenDay.usedPct` es mayor que 80.
- `sevenDay` o `fiveHour` pueden ser `null`.

Sin datos (no hay `rate_limits`, stdin vacío o JSON inválido): solo `{ "level": "unknown" }`.

El archivo está en `.claude/state/`, ignorado por Git.

## Comportamiento

- La statusline imprime `5h ▓▓▓░░ 42% (reinicia 18:30) · sem ▓░░░░ 18%` (hora local). Sin datos imprime `cuota: sin datos`.
- Nunca falla con excepción y siempre sale con código 0, para que una statusline rota no rompa la sesión.
- `HANDOFF.md` cuenta como pendiente si, sin los comentarios HTML, tiene contenido y no dice `Sin trabajo pendiente.`.

## Cómo probar

```powershell
node --test .claude/statusline/*.test.mjs
'{"rate_limits":{"five_hour":{"used_percentage":42,"resets_at":1797214510}}}' | node .claude/statusline/quota.mjs
node .claude/statusline/session-start.mjs
```

En Node 24 `node --test <carpeta>/` no encuentra los tests; usa el patrón `*.test.mjs` como arriba.
