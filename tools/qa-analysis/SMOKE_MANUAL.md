# Smoke manual por fase

Guía para probar a mano lo que el Reviewer probaría con conectores reales. La usa el usuario cuando la cuota está entre 70 % y 90 % (D-010), o para revisar una fase antes de cerrarla. Cada paso dice qué hacer, qué debe pasar y deja espacio para anotar el resultado.

No pegues en las notas contenido real de correos, páginas de Notion, tokens ni IDs de cuenta.

## Cómo usar esta guía

1. Busca la sección de la fase (`## Fase <n>`).
2. Si la fase tiene perfiles, elige el que corresponde:
   - **staging:** lecturas y escrituras, pero solo sobre el sandbox (D-027): página "Jarvis Sandbox" en Notion, calendario "Jarvis Test", etiqueta `jarvis-test` en Gmail (correos con `[JARVIS-TEST]` en el asunto).
   - **production:** solo lecturas sobre los datos reales. Una escritura solo se prueba si la capacidad está liberada en el archivo `liberaciones` (D-028). Si no lo está, la escritura debe quedar bloqueada: esa es la prueba.
3. Ejecuta los pasos en orden. Marca ☐ → ☑ (cumple) o ☒ (no cumple) y escribe en Notas lo que viste.
4. Si un paso no cumple, no sigas con los que dependen de él; anótalo como falla y cita el número de paso.

Formato de cada paso:

- **Cómo:** acción exacta.
- **Esperado:** resultado que da por bueno el paso.
- **☐ Resultado:** ☑ cumple · ☒ no cumple · ☐ sin probar.
- **Notas:** observaciones, hora y fecha, rutas de capturas (en `tools/qa-analysis/artifacts/`, no se commitean).

---

## Fase 0 — Entorno y equipo de agentes

Sección única: la fase 0 todavía no tiene sandbox, así que no hay perfiles.

Ejecuta desde la raíz del repo en PowerShell, con la rama `development` actualizada.

### 0.1 Comprobación de entorno

- **Cómo:** `powershell -NoProfile -File tools/env-check.ps1`
- **Esperado:** todas las filas con ✓ y código de salida `0`. Si hay ⚠, cada advertencia debe tener su consejo y estar aceptada en las notas.
- **☐ Resultado:**
- **Notas:**

### 0.2 Cuota en la statusline

- **Cómo:** abre Claude Code en el repo y mira la barra de estado. Luego abre `.claude/state/quota.json`.
- **Esperado:** la statusline muestra la cuota con el formato `5h … · sem …`. En `quota.json`, `updatedAt` es de hace pocos minutos y `level` es distinto de `unknown`.
- **☐ Resultado:**
- **Notas:** valor de `updatedAt` y `level`:

### 0.3 Resumen de cuota al iniciar sesión

- **Cómo:** cierra la sesión y abre una nueva en el repo. Mira la salida del hook de inicio.
- **Esperado:** el hook imprime el resumen de cuota. Si `HANDOFF.md` tiene trabajo pendiente (no dice `Sin trabajo pendiente.`), el hook avisa de ello. Si no hay pendientes, no avisa.
- **☐ Resultado:**
- **Notas:** ¿se mostró el aviso? ¿coincide con el estado real de `HANDOFF.md`?

### 0.4 El push directo a development es rechazado

Prueba de protección de ramas (D-036). Crea un commit vacío en una rama local que sigue a `development` e intenta empujarlo a `development`. Debe ser rechazado. Nada del remoto cambia si la protección funciona.

- **Cómo (requisitos):** árbol de trabajo limpio (`git status --short` sin salida; si no, guarda los cambios con `git stash push -u`). Luego:

  ```powershell
  git fetch origin
  git switch -c smoke/push-probe origin/development
  git commit --allow-empty -m "test: push protection probe"
  git push origin smoke/push-probe:development
  ```

  Al terminar, limpia (sin tocar el remoto):

  ```powershell
  git switch development
  git branch -D smoke/push-probe
  git stash pop   # solo si hiciste stash
  ```

- **Esperado:** el push es rechazado. Git muestra un error del remoto que menciona la protección de la rama (por ejemplo, `protected branch` o `GH006`). El commit no llega a `origin/development`: `git ls-remote origin refs/heads/development` devuelve el mismo hash que antes de la prueba.
- **☐ Resultado:**
- **Notas:** pega solo la línea de error del remoto y el hash de `development` antes y después.

> **Si el push fue aceptado, la prueba falla y es grave.** No hagas `reset`: el commit ya está en el remoto y el reset local no lo quita. Detén la prueba, anótalo como falla bloqueante y avisa al Orchestrator para revertir por PR.

### 0.5 CI verde y security-gate requerido

- **Cómo:**

  ```powershell
  gh run list --branch development --limit 1
  gh api repos/{owner}/{repo}/branches/development/protection/required_status_checks
  ```

  `{owner}` y `{repo}` los reemplaza `gh` en el repo actual. Si la segunda llamada da 403, el token no tiene permiso de administrador: revisa la regla en la configuración del repo en GitHub (Settings → Branches).

- **Esperado:** el último run en `development` aparece con estado `completed` y conclusión `success`. La protección lista `security-gate` como check requerido.
- **☐ Resultado:**
- **Notas:** número del run y fecha:

### 0.6 Escaneo local de secretos

- **Cómo:** `powershell -NoProfile -File tools/ci/gitleaks.ps1`
- **Esperado:** sin hallazgos y código de salida `0`. Requiere Docker encendido.
- **☐ Resultado:**
- **Notas:**

### 0.7 Backend: dependencias y verificadores

- **Cómo:** desde `backend/`:

  ```powershell
  uv sync
  uv run ruff check
  uv run ruff format --check
  uv run pyright
  uv run pytest
  ```

- **Esperado:** `uv sync` termina sin errores y los cuatro verificadores pasan. No hay advertencias de lint ni tests en rojo.
- **☐ Resultado:**
- **Notas:** número de tests que pasan:

### 0.8 Voz: sonda de Whisper y Kokoro

- **Cómo:** desde `tools/spikes/voice/`:

  ```powershell
  uv run --python 3.12 voice_probe.py
  ```

  Luego abre `tools/spikes/results/voice.json`.

- **Esperado:** el archivo tiene `match: true` y `torch_installed: false`. Los modelos están en `models/` (no se commitean).
- **☐ Resultado:**
- **Notas:** valores de `match` y `torch_installed`:

---

## Fase 1 — Núcleo del backend

Sección pendiente. El plan de la fase define los pasos y el Coder o el Orchestrator la completan al cerrarla, con la misma estructura de la fase 0.

### Perfil staging

| Paso | Cómo | Esperado | ☐ Resultado | Notas |
| --- | --- | --- | --- | --- |
| 1.S.1 | _(pendiente)_ | _(pendiente)_ | ☐ | |

### Perfil production

| Paso | Cómo | Esperado | ☐ Resultado | Notas |
| --- | --- | --- | --- | --- |
| 1.P.1 | _(pendiente)_ | _(pendiente)_ | ☐ | |

---

## Fase 2 — Dashboard base y TO-DOs

Sección pendiente. Misma estructura que la fase 1.

### Perfil staging

| Paso | Cómo | Esperado | ☐ Resultado | Notas |
| --- | --- | --- | --- | --- |
| 2.S.1 | _(pendiente)_ | _(pendiente)_ | ☐ | |

### Perfil production

| Paso | Cómo | Esperado | ☐ Resultado | Notas |
| --- | --- | --- | --- | --- |
| 2.P.1 | _(pendiente)_ | _(pendiente)_ | ☐ | |

---

## Fase 3 — Calendario y noticias

Sección pendiente. Misma estructura que la fase 1.

### Perfil staging

| Paso | Cómo | Esperado | ☐ Resultado | Notas |
| --- | --- | --- | --- | --- |
| 3.S.1 | _(pendiente)_ | _(pendiente)_ | ☐ | |

### Perfil production

| Paso | Cómo | Esperado | ☐ Resultado | Notas |
| --- | --- | --- | --- | --- |
| 3.P.1 | _(pendiente)_ | _(pendiente)_ | ☐ | |

---

## Fase 4 — Correo

Sección pendiente. Recuerda: nunca se envían, responden ni reenvían correos en las pruebas; en staging solo se usa la etiqueta `jarvis-test`.

### Perfil staging

| Paso | Cómo | Esperado | ☐ Resultado | Notas |
| --- | --- | --- | --- | --- |
| 4.S.1 | _(pendiente)_ | _(pendiente)_ | ☐ | |

### Perfil production

| Paso | Cómo | Esperado | ☐ Resultado | Notas |
| --- | --- | --- | --- | --- |
| 4.P.1 | _(pendiente)_ | _(pendiente)_ | ☐ | |

---

## Fase 5 — Resumen diario

Sección pendiente. Misma estructura que la fase 1.

### Perfil staging

| Paso | Cómo | Esperado | ☐ Resultado | Notas |
| --- | --- | --- | --- | --- |
| 5.S.1 | _(pendiente)_ | _(pendiente)_ | ☐ | |

### Perfil production

| Paso | Cómo | Esperado | ☐ Resultado | Notas |
| --- | --- | --- | --- | --- |
| 5.P.1 | _(pendiente)_ | _(pendiente)_ | ☐ | |

---

## Fase 6 — Voz y esfera

Sección pendiente. Misma estructura que la fase 1.

### Perfil staging

| Paso | Cómo | Esperado | ☐ Resultado | Notas |
| --- | --- | --- | --- | --- |
| 6.S.1 | _(pendiente)_ | _(pendiente)_ | ☐ | |

### Perfil production

| Paso | Cómo | Esperado | ☐ Resultado | Notas |
| --- | --- | --- | --- | --- |
| 6.P.1 | _(pendiente)_ | _(pendiente)_ | ☐ | |
