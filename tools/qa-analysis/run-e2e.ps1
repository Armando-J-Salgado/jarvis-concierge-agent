# End-to-end test runner for Jarvis (Playwright, Chromium only, FakeBrain).
#
# Phase 2 runs the dashboard scenarios in frontend/e2e (plan § 9). Phase 3 runs them all: the
# Dates and News scenarios and the phase 2 ones, which share the same seeded data (they are cheap).
# Phase 4 adds the mail scenarios (mail.spec.ts) and runs all of them again. Phase 5 adds the daily
# summary (summary.spec.ts) and runs all of them, phases 2 to 4 included. Phase 6 adds the orb
# (orb.spec.ts) and runs all of them, phases 2 to 5 included. Phase 6 also adds the voice
# (voice.spec.ts) and "Hey Jarvis" (wake.spec.ts, phase 6B: a generated WAV is the microphone): the backend
# runs with JARVIS_VOICE=fake (FakeSTT, FakeTTS and the fake wake detector), and the browser
# gets a fake microphone. Other phases have none yet and exit 0. The script builds the frontend if
# needed, prepares a throwaway data folder (never the real data/), starts the backend on a free
# port with JARVIS_BRAIN=fake, runs Playwright and stops
# the backend in every case, also when a test fails or the backend dies.
#
# Usage:
#   powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 2
#   powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 3
#   powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 4
#   powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 5
#   powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 6
#   powershell -NoProfile -File tools/qa-analysis/run-e2e.ps1 -Phase 2 -Headed
#
# Parameters:
#   -Phase <int>   Required. Phase of the general plan, 0 to 6 (validated).
#   -Headed        Optional. Runs the browser with a visible window (default: headless).
#
# Artifacts: Playwright writes failure screenshots to frontend/test-results/ (not committed).
# No traces and no HTML report are written: they would record the session token (D-046).
# The throwaway data folder (token, database, cassettes) is deleted at the end.
#
# Exit codes:
#   0  all e2e tests green (or, for a phase with none, nothing to run)
#   1  at least one e2e test failed, the build failed, or the backend stopped during the run
#   2  environment not ready (uv, Node, the Playwright package or Chromium missing, no free port)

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
$PortCandidates = 8801..8810

$RepoRoot = Join-Path $PSScriptRoot '..\..'
$BackendDir = Join-Path $RepoRoot 'backend'
$FrontendDir = Join-Path $RepoRoot 'frontend'

$mode = 'headless'
if ($Headed) {
    $mode = 'headed'
}

function Find-FreePort {
    param([int[]]$Candidates)
    foreach ($port in $Candidates) {
        $listener = $null
        try {
            $listener = New-Object System.Net.Sockets.TcpListener ([System.Net.IPAddress]::Loopback, $port)
            $listener.Start()
            return $port
        }
        catch {
            # Busy (for example a Jarvis server already running): try the next one.
        }
        finally {
            if ($null -ne $listener) {
                $listener.Stop()
            }
        }
    }
    return $null
}

function Test-ChromiumInstalled {
    # Headless runs need the headless shell; headed runs need the full browser.
    $root = Join-Path $env:LOCALAPPDATA 'ms-playwright'
    if (-not (Test-Path $root)) {
        return $false
    }
    $shell = Get-ChildItem -Path $root -Directory -Filter 'chromium_headless_shell-*' -ErrorAction SilentlyContinue
    $full = Get-ChildItem -Path $root -Directory -Filter 'chromium-*' -ErrorAction SilentlyContinue
    if ($Headed) {
        return ($null -ne $full) -and (@($full).Count -gt 0)
    }
    return ($null -ne $shell) -and (@($shell).Count -gt 0)
}

Write-Host "e2e runner: phase $Phase, $mode"

if ($Phase -ne 2 -and $Phase -ne 3 -and $Phase -ne 4 -and $Phase -ne 5 -and $Phase -ne 6) {
    Write-Host "no e2e tests for phase $Phase"
    exit $ExitOk
}

# ---- environment -------------------------------------------------------------

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host 'uv is not installed or not on PATH. Install uv, then run: cd backend; uv sync'
    exit $ExitEnvNotReady
}
if (-not (Get-Command npx -ErrorAction SilentlyContinue)) {
    Write-Host 'Node.js (npx) is not installed or not on PATH.'
    exit $ExitEnvNotReady
}
if (-not (Test-Path (Join-Path $FrontendDir 'node_modules\@playwright\test'))) {
    Write-Host 'The Playwright package is missing. Run: cd frontend; npm ci'
    exit $ExitEnvNotReady
}
if (-not (Test-ChromiumInstalled)) {
    Write-Host 'The Chromium browser for Playwright is missing. Run: cd frontend; npx playwright install chromium'
    exit $ExitEnvNotReady
}
$port = Find-FreePort -Candidates $PortCandidates
if ($null -eq $port) {
    Write-Host "no free port in $($PortCandidates[0])-$($PortCandidates[-1]); close the other Jarvis server and retry"
    exit $ExitEnvNotReady
}

# ---- frontend build (when dist is missing or older than the sources) ----------

$distIndex = Join-Path $FrontendDir 'dist\index.html'
$sources = @(Get-ChildItem -Path (Join-Path $FrontendDir 'src') -Recurse -File)
$sources += Get-Item -Path (Join-Path $FrontendDir 'index.html')
$newestSource = $sources | Sort-Object -Property LastWriteTime -Descending | Select-Object -First 1
$needsBuild = -not (Test-Path $distIndex)
if (-not $needsBuild) {
    $needsBuild = (Get-Item -Path $distIndex).LastWriteTime -lt $newestSource.LastWriteTime
}
if ($needsBuild) {
    Write-Host 'frontend/dist is missing or older than the sources: building it (npm run build)'
    Push-Location $FrontendDir
    try {
        & npm run build
        $buildExit = $LASTEXITCODE
    }
    finally {
        Pop-Location
    }
    if ($buildExit -ne 0) {
        Write-Host 'the frontend build failed'
        exit $ExitFailed
    }
}

# ---- throwaway data folder and backend ---------------------------------------

$Work = Join-Path ([System.IO.Path]::GetTempPath()) ('jarvis-e2e-' + [guid]::NewGuid().ToString('N'))
$Backend = $null
$playwrightExit = $ExitFailed
$envNames = @('JARVIS_BRAIN', 'JARVIS_VOICE', 'JARVIS_DATA_DIR', 'JARVIS_CONFIG_DIR', 'JARVIS_CASSETTE_DIR', 'JARVIS_PORT', 'JARVIS_E2E_BASE_URL')
$savedEnv = @{}
foreach ($name in $envNames) {
    $savedEnv[$name] = [System.Environment]::GetEnvironmentVariable($name, 'Process')
}

try {
    Push-Location $BackendDir
    try {
        & uv run python tests/seed_e2e.py $Work
        $seedExit = $LASTEXITCODE
    }
    finally {
        Pop-Location
    }
    if ($seedExit -ne 0) {
        Write-Host 'could not prepare the e2e data folder'
        exit $ExitFailed
    }

    $env:JARVIS_BRAIN = 'fake'
    $env:JARVIS_VOICE = 'fake'
    $env:JARVIS_DATA_DIR = Join-Path $Work 'data'
    $env:JARVIS_CONFIG_DIR = Join-Path $Work 'config'
    $env:JARVIS_CASSETTE_DIR = Join-Path $Work 'cassettes'
    $env:JARVIS_PORT = [string]$port
    $env:JARVIS_E2E_BASE_URL = "http://127.0.0.1:$port"

    $Backend = Start-Process -FilePath 'uv' -ArgumentList @('run', 'python', '-m', 'jarvis') `
        -WorkingDirectory $BackendDir -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $Work 'backend.out.log') `
        -RedirectStandardError (Join-Path $Work 'backend.err.log')

    $ready = $false
    for ($attempt = 0; $attempt -lt 60 -and -not $ready; $attempt++) {
        if ($Backend.HasExited) {
            break
        }
        try {
            $health = Invoke-WebRequest -Uri "http://127.0.0.1:$port/health" -UseBasicParsing -TimeoutSec 2
            $ready = ($health.StatusCode -eq 200)
        }
        catch {
            Start-Sleep -Seconds 1
        }
    }
    if (-not $ready) {
        Write-Host 'the backend did not start (see the logs in the e2e folder, removed at the end)'
        exit $ExitFailed
    }

    Push-Location $FrontendDir
    try {
        $playwrightArgs = @('playwright', 'test', '--reporter=list')
        if ($Headed) {
            $playwrightArgs += '--headed'
        }
        & npx @playwrightArgs
        $playwrightExit = $LASTEXITCODE
    }
    finally {
        Pop-Location
    }

    if ($Backend.HasExited) {
        Write-Host 'the backend stopped during the run'
        $playwrightExit = $ExitFailed
    }
}
finally {
    if ($null -ne $Backend -and -not $Backend.HasExited) {
        # uv starts python as a child: stop the whole tree.
        & taskkill /PID $Backend.Id /T /F | Out-Null
    }
    foreach ($name in $envNames) {
        [System.Environment]::SetEnvironmentVariable($name, $savedEnv[$name], 'Process')
    }
    if (Test-Path $Work) {
        Remove-Item -Path $Work -Recurse -Force -ErrorAction SilentlyContinue
    }
}

if ($playwrightExit -eq 0) {
    Write-Host 'e2e: all green'
    exit $ExitOk
}
Write-Host 'e2e: failures (see the list above; failure screenshots in frontend/test-results)'
exit $ExitFailed
