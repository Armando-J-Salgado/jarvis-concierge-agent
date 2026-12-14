# Comprobación de entorno para Jarvis (fase 0).
#
# Solo lee y diagnostica: no instala ni configura nada en la máquina.
# Cada chequeo es independiente; si uno falla, los demás siguen.
# Nunca imprime tokens, la salida de `gh auth status` ni valores de variables sensibles.
#
# Uso:
#   powershell -NoProfile -File tools/env-check.ps1          # tabla con ✓ ⚠ ✗
#   powershell -NoProfile -File tools/env-check.ps1 -Json    # solo JSON
#
# Código de salida: 1 si hay algún error; 0 si todo está ok o solo hay advertencias.

[CmdletBinding()]
param(
    [switch]$Json
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Continue'

$Symbols = @{
    ok      = '✓'
    warning = '⚠'
    error   = '✗'
}

$Colors = @{
    ok      = 'Green'
    warning = 'Yellow'
    error   = 'Red'
}

$MinNodeMajor = 20
$DiskErrorGb = 5
$DiskWarningGb = 10

function New-CheckResult {
    param(
        [Parameter(Mandatory)][ValidateSet('ok', 'warning', 'error')][string]$Status,
        [string]$Detail = '',
        [string]$Advice = ''
    )

    return [pscustomobject]@{
        Status = $Status
        Detail = $Detail
        Advice = $Advice
    }
}

function Test-CommandAvailable {
    param([Parameter(Mandatory)][string]$Command)

    return [bool](Get-Command -Name $Command -ErrorAction SilentlyContinue)
}

function Invoke-NativeQuiet {
    # Ejecuta un comando nativo y devuelve su código de salida y su salida.
    # stderr se descarta con 2>$null (nunca 2>&1: en PS 5.1 envuelve líneas en ErrorRecord).
    param(
        [Parameter(Mandatory)][string]$Command,
        [string[]]$Arguments = @()
    )

    $global:LASTEXITCODE = 0
    $output = & $Command @Arguments 2>$null
    $exitCode = $global:LASTEXITCODE

    return [pscustomobject]@{
        ExitCode = $exitCode
        Output   = @($output)
    }
}

function Get-ToolVersion {
    # Devuelve la primera línea de la salida de versión, '' si no hay salida, o $null si no está disponible.
    param(
        [Parameter(Mandatory)][string]$Command,
        [string[]]$Arguments = @('--version')
    )

    if (-not (Test-CommandAvailable -Command $Command)) {
        return $null
    }

    $result = Invoke-NativeQuiet -Command $Command -Arguments $Arguments
    if ($result.ExitCode -ne 0) {
        return $null
    }

    $firstLine = $result.Output | Select-Object -First 1
    return ([string]$firstLine).Trim()
}

function Test-NodeCheck {
    $version = Get-ToolVersion -Command 'node' -Arguments @('-v')

    if ($null -eq $version) {
        return New-CheckResult -Status 'error' -Detail 'ausente' `
            -Advice "Instala Node.js $MinNodeMajor o superior: https://nodejs.org"
    }

    if ($version -notmatch '^v?(\d+)\.') {
        return New-CheckResult -Status 'error' -Detail "versión no reconocida: $version" `
            -Advice "Instala Node.js $MinNodeMajor o superior: https://nodejs.org"
    }

    $major = [int]$Matches[1]
    if ($major -lt $MinNodeMajor) {
        return New-CheckResult -Status 'error' -Detail "$version (se requiere $MinNodeMajor o superior)" `
            -Advice "Actualiza Node.js a la versión $MinNodeMajor o superior: https://nodejs.org"
    }

    return New-CheckResult -Status 'ok' -Detail $version
}

function Test-NpmCheck {
    $version = Get-ToolVersion -Command 'npm' -Arguments @('-v')

    if ($null -eq $version) {
        return New-CheckResult -Status 'error' -Detail 'ausente' `
            -Advice 'npm viene con Node.js. Reinstala Node.js: https://nodejs.org'
    }

    return New-CheckResult -Status 'ok' -Detail "v$version"
}

function Test-UvCheck {
    $version = Get-ToolVersion -Command 'uv'

    if ($null -eq $version) {
        return New-CheckResult -Status 'error' -Detail 'ausente' `
            -Advice 'Instala uv: https://docs.astral.sh/uv/'
    }

    return New-CheckResult -Status 'ok' -Detail $version
}

function Test-PythonCheck {
    if (-not (Test-CommandAvailable -Command 'uv')) {
        return New-CheckResult -Status 'error' -Detail 'no se puede comprobar (uv ausente)' `
            -Advice 'Instala uv (https://docs.astral.sh/uv/) y luego ejecuta: uv python install 3.12'
    }

    $result = Invoke-NativeQuiet -Command 'uv' -Arguments @('python', 'find', '3.12')
    if ($result.ExitCode -ne 0) {
        return New-CheckResult -Status 'error' -Detail 'Python 3.12 no encontrado' `
            -Advice 'Ejecuta: uv python install 3.12'
    }

    return New-CheckResult -Status 'ok' -Detail 'encontrado'
}

function Test-GitCheck {
    $version = Get-ToolVersion -Command 'git' -Arguments @('--version')

    if ($null -eq $version) {
        return New-CheckResult -Status 'error' -Detail 'ausente' `
            -Advice 'Instala Git para Windows: https://git-scm.com'
    }

    return New-CheckResult -Status 'ok' -Detail $version
}

function Test-GhAuthCheck {
    if (-not (Test-CommandAvailable -Command 'gh')) {
        return New-CheckResult -Status 'error' -Detail 'GitHub CLI ausente' `
            -Advice 'Instala GitHub CLI (https://cli.github.com) y luego ejecuta: gh auth login'
    }

    # Solo interesa el código de salida; la salida de gh no se muestra ni se guarda.
    $result = Invoke-NativeQuiet -Command 'gh' -Arguments @('auth', 'status')
    if ($result.ExitCode -ne 0) {
        return New-CheckResult -Status 'error' -Detail 'no autenticado' `
            -Advice 'Ejecuta: gh auth login'
    }

    return New-CheckResult -Status 'ok' -Detail 'autenticado'
}

function Test-DockerCheck {
    if (-not (Test-CommandAvailable -Command 'docker')) {
        return New-CheckResult -Status 'warning' -Detail 'ausente' `
            -Advice 'Opcional: solo lo necesita gitleaks local. Instala Docker Desktop si lo vas a usar.'
    }

    $result = Invoke-NativeQuiet -Command 'docker' -Arguments @('info')
    if ($result.ExitCode -ne 0) {
        return New-CheckResult -Status 'warning' -Detail 'daemon apagado' `
            -Advice 'Abre Docker Desktop. Solo lo necesita gitleaks local; no bloquea el desarrollo.'
    }

    return New-CheckResult -Status 'ok' -Detail 'daemon activo'
}

function Test-ClaudeCodeCheck {
    $version = Get-ToolVersion -Command 'claude' -Arguments @('--version')

    if ($null -eq $version) {
        return New-CheckResult -Status 'error' -Detail 'ausente' `
            -Advice 'Instala Claude Code: npm install -g @anthropic-ai/claude-code'
    }

    return New-CheckResult -Status 'ok' -Detail $version
}

function Test-PersonalConfigCheck {
    $path = Join-Path -Path $env:USERPROFILE -ChildPath '.claude-personal'

    if (-not (Test-Path -LiteralPath $path -PathType Container)) {
        return New-CheckResult -Status 'error' -Detail '%USERPROFILE%\.claude-personal no existe' `
            -Advice 'Crea la carpeta %USERPROFILE%\.claude-personal (cuenta personal de Jarvis).'
    }

    return New-CheckResult -Status 'ok' -Detail '%USERPROFILE%\.claude-personal presente'
}

function Test-ApiKeyCheck {
    # Solo se informa en qué ámbito está definida; el valor nunca se lee para mostrarlo.
    $scopes = @()

    if (-not [string]::IsNullOrEmpty($env:ANTHROPIC_API_KEY)) {
        $scopes += 'proceso'
    }
    if (-not [string]::IsNullOrEmpty([Environment]::GetEnvironmentVariable('ANTHROPIC_API_KEY', 'User'))) {
        $scopes += 'usuario'
    }
    if (-not [string]::IsNullOrEmpty([Environment]::GetEnvironmentVariable('ANTHROPIC_API_KEY', 'Machine'))) {
        $scopes += 'máquina'
    }

    if ($scopes.Count -gt 0) {
        return New-CheckResult -Status 'error' -Detail ('definida en: ' + ($scopes -join ', ')) `
            -Advice 'Quita ANTHROPIC_API_KEY de proceso, usuario y máquina. Con ella definida, Jarvis cobraría por API.'
    }

    return New-CheckResult -Status 'ok' -Detail 'no definida'
}

function Test-DiskCheck {
    $drive = Get-PSDrive -Name 'C' -ErrorAction Stop
    $freeGb = [math]::Round($drive.Free / 1GB, 1)
    $detail = "$freeGb GB libres"

    if ($freeGb -lt $DiskErrorGb) {
        return New-CheckResult -Status 'error' -Detail "$detail (mínimo $DiskErrorGb GB)" `
            -Advice "Libera espacio en C:. Se recomiendan $DiskWarningGb GB o más."
    }

    if ($freeGb -lt $DiskWarningGb) {
        return New-CheckResult -Status 'warning' -Detail "$detail (recomendado $DiskWarningGb GB)" `
            -Advice "Libera espacio en C:. Se recomiendan $DiskWarningGb GB o más."
    }

    return New-CheckResult -Status 'ok' -Detail $detail
}

# Orden y nombres según docs/Plans/PHASE_0_entorno-y-agentes.md § 6.
$Checks = @(
    @{ Name = 'Node';                Function = 'Test-NodeCheck' },
    @{ Name = 'npm';                 Function = 'Test-NpmCheck' },
    @{ Name = 'uv';                  Function = 'Test-UvCheck' },
    @{ Name = 'Python 3.12 vía uv';  Function = 'Test-PythonCheck' },
    @{ Name = 'Git';                 Function = 'Test-GitCheck' },
    @{ Name = 'GitHub CLI';          Function = 'Test-GhAuthCheck' },
    @{ Name = 'Docker';              Function = 'Test-DockerCheck' },
    @{ Name = 'Claude Code';         Function = 'Test-ClaudeCodeCheck' },
    @{ Name = 'Config personal';     Function = 'Test-PersonalConfigCheck' },
    @{ Name = 'API key';             Function = 'Test-ApiKeyCheck' },
    @{ Name = 'Disco libre en C:';   Function = 'Test-DiskCheck' }
)

function Invoke-AllChecks {
    $rows = New-Object System.Collections.ArrayList

    foreach ($check in $Checks) {
        try {
            $result = @(& $check.Function) | Select-Object -Last 1
            if ($null -eq $result) {
                $result = New-CheckResult -Status 'error' -Detail 'el chequeo no devolvió resultado' `
                    -Advice 'Revisa este chequeo a mano.'
            }
        }
        catch {
            $result = New-CheckResult -Status 'error' `
                -Detail ('chequeo fallido (' + $_.Exception.GetType().Name + ')') `
                -Advice 'Revisa este chequeo a mano.'
        }

        [void]$rows.Add([pscustomobject]@{
                name   = $check.Name
                status = $result.Status
                detail = $result.Detail
                advice = $result.Advice
            })
    }

    return , $rows.ToArray()
}

function Get-Summary {
    param([Parameter(Mandatory)][object[]]$Rows)

    $okCount = @($Rows | Where-Object { $_.status -eq 'ok' }).Count
    $warningCount = @($Rows | Where-Object { $_.status -eq 'warning' }).Count
    $errorCount = @($Rows | Where-Object { $_.status -eq 'error' }).Count

    return [pscustomobject]@{
        ok       = $okCount
        warning  = $warningCount
        error    = $errorCount
        exitCode = $(if ($errorCount -gt 0) { 1 } else { 0 })
    }
}

function Write-TableReport {
    param(
        [Parameter(Mandatory)][object[]]$Rows,
        [Parameter(Mandatory)][object]$Summary
    )

    Write-Host 'Comprobación de entorno para Jarvis'
    Write-Host ''

    foreach ($row in $Rows) {
        $line = '{0} {1,-22} {2}' -f $Symbols[$row.status], $row.name, $row.detail
        Write-Host $line -ForegroundColor $Colors[$row.status]

        if ($row.status -ne 'ok' -and -not [string]::IsNullOrEmpty($row.advice)) {
            Write-Host ('    -> ' + $row.advice) -ForegroundColor DarkGray
        }
    }

    Write-Host ''
    Write-Host ('Resumen: {0} ok, {1} advertencias, {2} errores' -f $Summary.ok, $Summary.warning, $Summary.error)
}

function Invoke-Main {
    $rows = Invoke-AllChecks
    $summary = Get-Summary -Rows $rows

    if ($Json) {
        $payload = [pscustomobject]@{
            checks  = $rows
            summary = $summary
        }
        Write-Output ($payload | ConvertTo-Json -Depth 4)
    }
    else {
        $previousEncoding = [Console]::OutputEncoding
        try {
            [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
        }
        catch {
            # Si la consola no permite cambiar la codificación, se muestra tal cual.
        }

        try {
            Write-TableReport -Rows $rows -Summary $summary
        }
        finally {
            try {
                [Console]::OutputEncoding = $previousEncoding
            }
            catch {
                # Nada que restaurar si la consola no es accesible.
            }
        }
    }

    $script:ExitCode = [int]$summary.exitCode
}

$script:ExitCode = 1

try {
    Invoke-Main
}
catch {
    if ($Json) {
        Write-Output ([pscustomobject]@{
                checks  = @()
                summary = [pscustomobject]@{ ok = 0; warning = 0; error = 1; exitCode = 1 }
                fatal   = $_.Exception.GetType().Name
            } | ConvertTo-Json -Depth 4)
    }
    else {
        Write-Host ('Error inesperado en la comprobación (' + $_.Exception.GetType().Name + ')') -ForegroundColor Red
    }
    $script:ExitCode = 1
}

exit $script:ExitCode
