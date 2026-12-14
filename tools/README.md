# tools

Herramientas de desarrollo. No forman parte de Jarvis en ejecución.

| Ruta | Para qué | Llega con |
| --- | --- | --- |
| `env-check.ps1` | Comprueba que el entorno tenga todo lo necesario | Comprobación de entorno (fase 0) |
| `ci/` | `gitleaks.ps1` (revisión local de secretos) y `protect-branches.ps1` | CI con security gate (fase 0) |
| `qa-analysis/` | Scripts e2e y de integración, smoke manual y reportes del Reviewer | Carpeta de QA (fase 0) |
| `spikes/` | Pruebas técnicas desechables (cerebro, voz). Sus resultados crudos están ignorados por Git | Spikes (fase 0) |

## env-check.ps1

Comprueba en un solo paso que la PC tiene lo necesario para desarrollar Jarvis. Solo lee y diagnostica: no instala ni configura nada. Cada chequeo es independiente; si uno falla, los demás siguen. Nunca imprime tokens, la salida de `gh auth status` ni valores de variables sensibles (la API key solo se reporta por ámbito: proceso, usuario o máquina).

### Qué comprueba

| Chequeo | Falla si | Severidad |
| --- | --- | --- |
| Node | ausente o menor que 20 | error |
| npm | ausente | error |
| uv | ausente | error |
| Python 3.12 vía uv | `uv python find 3.12` no lo encuentra | error |
| Git | ausente | error |
| GitHub CLI | `gh auth status` no está autenticado | error |
| Docker | ausente o daemon apagado (`docker info`) | advertencia |
| Claude Code | ausente | error |
| Config personal | no existe `%USERPROFILE%\.claude-personal` | error |
| API key | `ANTHROPIC_API_KEY` definida en proceso, usuario o máquina | error |
| Disco libre en C: | menos de 5 GB (error) o menos de 10 GB (advertencia) | según umbral |

Cada fila que no está en ok trae un consejo de qué hacer.

### Uso

Desde la raíz del repo, con Windows PowerShell 5.1:

```powershell
powershell -NoProfile -File tools/env-check.ps1        # tabla con ✓ ⚠ ✗ y consejos
powershell -NoProfile -File tools/env-check.ps1 -Json  # solo JSON (lo usa el Reviewer)
```

Salida JSON: `checks` (lista con `name`, `status` = `ok`/`warning`/`error`, `detail`, `advice`) y `summary` (`ok`, `warning`, `error`, `exitCode`).

### Código de salida

- `0`: todo está ok, o solo hay advertencias.
- `1`: hay al menos un error.

### Cómo probarlo

Ejecútalo y revisa la tabla. Para simular un fallo sin tocar la máquina, antepón al `PATH` de la sesión una carpeta con un `uv.cmd` que devuelva código 1 en `uv python ...`; debe aparecer ✗ con el consejo `uv python install 3.12` y salir con código 1.
