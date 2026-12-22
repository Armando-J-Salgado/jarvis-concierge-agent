# Integration test runner for Jarvis (backend, FakeBrain).
#
# From phase 1 on, the script runs the integration tests of the backend (pytest marker
# "integration", FakeBrain): every phase runs the whole marker, so the phases that came before keep
# their tests green. Phase 0 has none and exits 0. The interface (parameters and exit codes) is
# fixed; later phases only add tests with the marker.
#
# Usage:
#   powershell -NoProfile -File tools/qa-analysis/run-integration.ps1 -Phase 1
#
# Parameters:
#   -Phase <int>   Required. Phase of the general plan, 0 to 6 (validated).
#
# Exit codes:
#   0  all integration tests green (or, for a phase with none, nothing to run)
#   1  at least one integration test failed
#   2  environment not ready (uv missing, or the backend folder is not where it should be)

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateRange(0, 6)]
    [int]$Phase
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$ExitOk = 0
$ExitFailed = 1
$ExitEnvNotReady = 2

$RepoRoot = Join-Path $PSScriptRoot '..\..'
$BackendDir = Join-Path $RepoRoot 'backend'

Write-Host "integration runner: phase $Phase"

if ($Phase -lt 1) {
    Write-Host "no integration tests for phase $Phase"
    exit $ExitOk
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host 'uv is not installed or not on PATH. Install uv, then run: cd backend; uv sync'
    exit $ExitEnvNotReady
}

if (-not (Test-Path (Join-Path $BackendDir 'pyproject.toml'))) {
    Write-Host "backend folder not found: $BackendDir"
    exit $ExitEnvNotReady
}

Push-Location $BackendDir
try {
    & uv run pytest -m integration
    $pytestExit = $LASTEXITCODE
}
finally {
    Pop-Location
}

if ($pytestExit -eq 0) {
    Write-Host 'integration tests: green'
    exit $ExitOk
}

Write-Host "integration tests: failed (pytest exit code $pytestExit)"
exit $ExitFailed
