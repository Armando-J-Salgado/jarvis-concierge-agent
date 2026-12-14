# Local secret scan with gitleaks (same image version as the CI gitleaks stage).
#
# Without -Staged: scans the whole repository, including its git history.
# With -Staged:    scans only the changes that are staged for commit.
#
# Usage (from the repo root, Windows PowerShell 5.1):
#   powershell -NoProfile -File tools/ci/gitleaks.ps1           # full repo and history
#   powershell -NoProfile -File tools/ci/gitleaks.ps1 -Staged   # staged changes only
#
# Exit codes:
#   0  no leaks found
#   1  leaks found (see the report; secrets are redacted)
#   2  could not run the scan (Docker missing or inactive, or gitleaks failed)

[CmdletBinding()]
param(
    [switch]$Staged
)

Set-StrictMode -Version Latest
# Native commands are checked through $LASTEXITCODE, so errors do not stop the script.
$ErrorActionPreference = 'Continue'

# Keep this version identical to the gitleaks image in .github/workflows/ci.yaml.
$GitleaksImage = 'zricethezav/gitleaks:v8.30.1'

# tools/ci/ -> repo root, resolved from the script location (not from the current directory).
$RepoRoot = (Resolve-Path -LiteralPath (Join-Path -Path $PSScriptRoot -ChildPath '..\..')).Path
# Docker volume syntax is more reliable with forward slashes.
$Mount = ($RepoRoot -replace '\\', '/') + ':/repo'

if (-not (Get-Command -Name docker -ErrorAction SilentlyContinue)) {
    Write-Host 'No se encontró Docker. Instálalo y ejecuta de nuevo el escaneo.' -ForegroundColor Red
    exit 2
}

& docker info --format '{{.ServerVersion}}' *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Docker no está activo (el daemon no responde). Inicia Docker Desktop y vuelve a intentar.' -ForegroundColor Red
    exit 2
}

# git inside the container sees the mounted repo as foreign-owned; allow it explicitly.
$dockerArgs = @(
    'run', '--rm',
    '-v', $Mount,
    '-e', 'GIT_CONFIG_COUNT=1',
    '-e', 'GIT_CONFIG_KEY_0=safe.directory',
    '-e', 'GIT_CONFIG_VALUE_0=*',
    $GitleaksImage,
    'git'
)
if ($Staged) {
    Write-Host 'Escaneando solo los cambios preparados (staged)...'
    $dockerArgs += '--staged'
} else {
    Write-Host 'Escaneando el repositorio completo con su historial...'
}
$dockerArgs += @('--redact', '--exit-code', '1', '/repo')

& docker @dockerArgs
$code = $LASTEXITCODE

switch ($code) {
    0 {
        Write-Host 'Sin hallazgos de secretos.' -ForegroundColor Green
        exit 0
    }
    1 {
        Write-Host 'gitleaks encontró posibles secretos. Revisa el reporte; los valores van ocultos.' -ForegroundColor Red
        exit 1
    }
    default {
        Write-Host "gitleaks no pudo completar el escaneo (código $code)." -ForegroundColor Red
        exit 2
    }
}
