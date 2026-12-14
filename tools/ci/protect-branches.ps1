# Applies branch protection to "development" and "master" (plan 9.3).
#
# Reference only (D-036): the user applies the rule manually in GitHub; the Orchestrator does not run it.
# It requires the single aggregated check "security-gate", blocks direct pushes (also for admins),
# and blocks force pushes and branch deletion. It requires a PR but no approvals,
# because the owner cannot approve their own PRs.
#
# Usage (Windows PowerShell 5.1, gh authenticated with an account that can admin the repo):
#   powershell -NoProfile -File tools/ci/protect-branches.ps1 -WhatIf   # prints the JSON only, no API calls
#   powershell -NoProfile -File tools/ci/protect-branches.ps1           # applies and prints the result
#
# Exit codes: 0 applied (or -WhatIf printed); 1 a gh call failed.

[CmdletBinding()]
param(
    [switch]$WhatIf
)

Set-StrictMode -Version Latest
# Native commands are checked through $LASTEXITCODE.
$ErrorActionPreference = 'Continue'

$Branches = @('development', 'master')

# Body sent to PUT repos/{owner}/{repo}/branches/{branch}/protection.
$ProtectionJson = @'
{
  "required_status_checks": {
    "strict": true,
    "contexts": ["security-gate"]
  },
  "enforce_admins": true,
  "required_pull_request_reviews": {
    "required_approving_review_count": 0
  },
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
'@

if ($WhatIf) {
    # No API calls in -WhatIf mode, so the repo is shown as a placeholder.
    Write-Host 'WhatIf: no se llama a la API. Se aplicaría lo siguiente:' -ForegroundColor Yellow
    foreach ($branch in $Branches) {
        Write-Host ''
        Write-Host "PUT repos/<owner>/<repo>/branches/$branch/protection"
        Write-Host $ProtectionJson
    }
    exit 0
}

if (-not (Get-Command -Name gh -ErrorAction SilentlyContinue)) {
    Write-Host 'No se encontró GitHub CLI (gh). Instálalo y autentícate con gh auth login.' -ForegroundColor Red
    exit 1
}

$repoJson = & gh repo view --json owner,name
if ($LASTEXITCODE -ne 0) {
    Write-Host 'No se pudo leer el repositorio con gh repo view.' -ForegroundColor Red
    exit 1
}
$repo = ($repoJson | Out-String) | ConvertFrom-Json
$repoSlug = "$($repo.owner.login)/$($repo.name)"

foreach ($branch in $Branches) {
    Write-Host "Aplicando protección a '$branch' en $repoSlug..."
    $ProtectionJson | & gh api -X PUT "repos/$repoSlug/branches/$branch/protection" --input - | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Falló la protección de '$branch'." -ForegroundColor Red
        exit 1
    }
}

# Evidence: the configuration GitHub stored for each branch.
foreach ($branch in $Branches) {
    Write-Host ''
    Write-Host "Configuración resultante de '$branch':" -ForegroundColor Green
    & gh api "repos/$repoSlug/branches/$branch/protection"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "No se pudo leer la protección de '$branch'." -ForegroundColor Red
        exit 1
    }
}
exit 0
