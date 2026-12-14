# End-to-end test runner for Jarvis (Playwright, FakeBrain).
#
# Status: placeholder. Prints a marker and exits 0 until phase 2 adds the e2e tests.
# The interface (parameters and exit codes) is fixed now so later phases only fill the body.
#
# Usage:
#   powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 2
#   powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 2 -Headed
#
# Parameters:
#   -Phase <int>   Required. Phase of the general plan, 0 to 6 (validated).
#   -Headed        Optional. Runs the browser with a visible window (default: headless).
#
# Exit codes:
#   0  all e2e tests green (or, while placeholder, nothing to run)
#   1  at least one e2e test failed
#   2  environment not ready (e.g. Node, Playwright browsers or the FakeBrain are missing)

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateRange(0, 6)]
    [int]$Phase,

    [switch]$Headed
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$ExitOk = 0
$ExitFailed = 1
$ExitEnvNotReady = 2

$mode = 'headless'
if ($Headed) {
    $mode = 'headed'
}

Write-Host "e2e runner: phase $Phase, $mode"
Write-Host 'no e2e tests yet (phase 2)'

exit $ExitOk
