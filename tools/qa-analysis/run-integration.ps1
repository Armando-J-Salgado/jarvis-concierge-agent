# Integration test runner for Jarvis (backend, FakeBrain).
#
# Status: placeholder. Prints a marker and exits 0 until phase 1 adds the integration tests.
# The interface (parameters and exit codes) is fixed now so later phases only fill the body.
#
# Usage:
#   powershell -NoProfile -File tools/qa-analysis/run-integration.ps1 -Phase 1
#
# Parameters:
#   -Phase <int>   Required. Phase of the general plan, 0 to 6 (validated).
#
# Exit codes:
#   0  all integration tests green (or, while placeholder, nothing to run)
#   1  at least one integration test failed
#   2  environment not ready (e.g. uv, Python 3.12 or the backend dependencies are missing)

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

Write-Host "integration runner: phase $Phase"
Write-Host 'no integration tests yet (phase 1)'

exit $ExitOk
