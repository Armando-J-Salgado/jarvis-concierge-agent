# tools/ci

Scripts de seguridad del flujo de PRs (D-007, D-008). El workflow de GitHub Actions vive en `.github/workflows/ci.yaml`; estos scripts son su contraparte local.

## Archivos clave

| Archivo | Para qué | Quién lo corre |
| --- | --- | --- |
| `gitleaks.ps1` | Busca secretos en el repo y su historial (`-Staged`: solo lo preparado). Misma versión de gitleaks que el CI | El Orchestrator, antes de abrir cada PR |
| `protect-branches.ps1` | Referencia de la protección esperada de `development` y `master`. `-WhatIf` imprime el JSON | Nadie por defecto: la regla la aplica el usuario a mano (D-036) |
| `../../.github/workflows/ci.yaml` | CI en tres etapas: `tests-and-lint` → `gitleaks` → `trivy-sbom` (cada una depende de la anterior), más el job `security-gate` que las agrega | GitHub, en cada PR a `development` y `master` |
| `../../.trivyignore` | Excepciones del security gate. Hoy no tiene ninguna | Trivy, en la etapa `trivy-sbom` |

## Uso

Desde la raíz del repo, con Windows PowerShell 5.1 y Docker activo:

```powershell
powershell -NoProfile -File tools/ci/gitleaks.ps1           # repo completo con historial
powershell -NoProfile -File tools/ci/gitleaks.ps1 -Staged   # solo cambios preparados
powershell -NoProfile -File tools/ci/protect-branches.ps1 -WhatIf   # muestra el JSON; no llama a la API
```

La protección de ramas la define el usuario en GitHub (D-036). El único check que exige es `security-gate`. Sin `-WhatIf`, `protect-branches.ps1` la aplicaría con `gh api` (requiere una cuenta que administre el repo), pero no forma parte del flujo.

## Códigos de salida

| Script | Código | Significado |
| --- | --- | --- |
| `gitleaks.ps1` | 0 | Sin hallazgos |
| `gitleaks.ps1` | 1 | Hay posibles secretos. Los valores van ocultos (`--redact`) |
| `gitleaks.ps1` | 2 | No se pudo escanear: Docker ausente o apagado, o error de gitleaks |
| `protect-branches.ps1` | 0 | Aplicado, o `-WhatIf` impreso |
| `protect-branches.ps1` | 1 | Falló una llamada a `gh` o falta `gh` |

## Qué bloquea el CI

- **`tests-and-lint`:** tests, linters y type checks del backend, tests de la statusline y, cuando exista `frontend/package.json`, eslint, tsc, vitest y build. Si falla, no corren las etapas siguientes.
- **`gitleaks`:** cualquier secreto en el historial. Imagen `zricethezav/gitleaks:v8.30.1`.
- **`trivy-sbom`:** genera `sbom.cdx.json` (CycloneDX) y lo sube como artefacto siempre (`if: always()`). Luego el gate bloquea **cualquier** CRITICAL o HIGH, tenga o no fix (D-008). Imagen `aquasec/trivy:0.77.0`.
- **`security-gate`:** el único check requerido por la protección de ramas (D-036). Corre siempre (`if: always()`) y pasa solo si las tres etapas terminaron en `success`. Si alguna falla, se salta o se cancela, falla.

## Política de `.trivyignore`

- Por defecto no hay excepciones. Una excepción solo se agrega si no hay otra salida.
- Formato obligatorio, una por CVE:

  ```
  # <CVE> — motivo — fecha — revisar antes de <fecha>
  <CVE>
  ```

- Cada excepción se registra también en `DECISIONS.md`.
- Al vencer la fecha de revisión, se quita o se renueva con un motivo nuevo.

## Política de versiones

- Las acciones de terceros van fijadas por SHA de commit, con la versión en un comentario. Las imágenes Docker van fijadas por versión. No se usa `latest`.
- Al actualizar una versión, cambia el script local y el CI en el mismo PR para que sigan iguales (gitleaks).

## Cómo probar

1. **Gitleaks en limpio:** `gitleaks.ps1` y `gitleaks.ps1 -Staged` deben dar código 0.
2. **Gitleaks con hallazgo:** agrega un archivo con una clave falsa de alta entropía (por ejemplo `api_key = "<cadena aleatoria>"`), prepáralo con `git add`, corre `gitleaks.ps1 -Staged` (código 1) y quítalo con `git reset -- <archivo>` y bórralo. No uses patrones de proveedores reales.
3. **Sin Docker:** con `DOCKER_HOST` apuntando a un puerto cerrado, `gitleaks.ps1` debe dar código 2 con el mensaje de Docker inactivo.
4. **Protección:** `protect-branches.ps1 -WhatIf` imprime el JSON sin llamar a la API.
5. **Gate de Trivy:** en una copia fuera del repo, con un `package-lock.json` que fije una versión vieja de lodash, `trivy fs --scanners vuln,misconfig --severity HIGH,CRITICAL --exit-code 1 --ignorefile .trivyignore .` debe dar código 1.
