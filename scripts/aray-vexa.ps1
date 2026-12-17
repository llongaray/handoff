[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('start', 'stop', 'status', 'join', 'leave', 'bot', 'tasks', 'report', 'painel')]
    [string]$Action = 'painel',
    [Parameter(Position = 1, ValueFromRemainingArguments)]
    [string[]]$Arguments = @()
)

$ErrorActionPreference = 'Stop'
# Sessões filhas do PowerShell 7 herdam um PSModulePath que impede o 5.1 de carregar módulos nativos.
if ($PSVersionTable.PSEdition -eq 'Desktop') { $env:PSModulePath = "$PSHOME\Modules" }
$Distro = 'ARAY-Vexa'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$ProjectLinux = '/mnt/' + $RepoRoot.Substring(0, 1).ToLowerInvariant() + $RepoRoot.Substring(2).Replace('\', '/')
function Invoke-WslRoot([string[]]$WslArgs) {
    & wsl.exe -d $Distro -u root -- @WslArgs
    if ($LASTEXITCODE -ne 0) { throw "Comando WSL falhou ($LASTEXITCODE)." }
}

# O WSL encerra a distro (e com ela o Docker) poucos segundos após o último wsl.exe.
# Um único processo oculto a mantém ativa entre "start" e "stop".
function Get-VexaKeepAlive {
    Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" |
        Where-Object { $_.CommandLine -match '-d\s+ARAY-Vexa\b.*\bsleep\s+infinity' }
}

function Start-VexaStack {
    if (!(Get-VexaKeepAlive)) {
        Start-Process -FilePath 'wsl.exe' -WindowStyle Hidden -ArgumentList @('-d', $Distro, '--exec', '/usr/bin/sleep', 'infinity')
    }
    Invoke-WslRoot @('/usr/bin/bash', "$ProjectLinux/scripts/wsl/start-vexa.sh")
}

switch ($Action) {
    'start' {
        Start-VexaStack
        Invoke-WslRoot @('/usr/bin/docker', 'compose', '--env-file', '/opt/aray-vexa/deploy/compose/.env', '-p', 'aray-vexa', '-f', '/opt/aray-vexa/deploy/compose/docker-compose.yml', '-f', '/opt/aray-vexa/deploy/compose/docker-compose.aray-limits.yml', 'ps')
        Invoke-WslRoot @('/usr/bin/docker', 'compose', '--env-file', '/opt/aray-vexa/deploy/compose/.env', '-p', 'aray-vexa-stt', '-f', '/opt/aray-vexa/deploy/transcription/docker-compose.cpu.yml', '-f', '/opt/aray-vexa/deploy/transcription/docker-compose.transcription-aray.yml', 'ps')
    }
    'stop' {
        Invoke-WslRoot @('/usr/bin/bash', "$ProjectLinux/scripts/wsl/stop-vexa.sh")
        Get-VexaKeepAlive | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -Confirm:$false -ErrorAction SilentlyContinue }
    }
    'status' {
        $runningDistros = @(wsl.exe --list --running --quiet | ForEach-Object { ([string]$_).Replace([string][char]0, '').Trim() } | Where-Object { $_ })
        if ($runningDistros -notcontains $Distro) {
            Write-Output 'ARAY-Vexa está parado.'
            exit 0
        }
        $active = & wsl.exe -d $Distro -u root -- /usr/bin/systemctl is-active docker.service 2>$null
        if ($LASTEXITCODE -ne 0 -or $active.Trim() -ne 'active') {
            Write-Output 'ARAY-Vexa está parado.'
            exit 0
        }
        Invoke-WslRoot @('/usr/bin/docker', 'compose', '--env-file', '/opt/aray-vexa/deploy/compose/.env', '-p', 'aray-vexa', '-f', '/opt/aray-vexa/deploy/compose/docker-compose.yml', '-f', '/opt/aray-vexa/deploy/compose/docker-compose.aray-limits.yml', 'ps')
        Invoke-WslRoot @('/usr/bin/docker', 'compose', '--env-file', '/opt/aray-vexa/deploy/compose/.env', '-p', 'aray-vexa-stt', '-f', '/opt/aray-vexa/deploy/transcription/docker-compose.cpu.yml', '-f', '/opt/aray-vexa/deploy/transcription/docker-compose.transcription-aray.yml', 'ps')
    }
    { $_ -in 'join', 'leave', 'bot', 'tasks', 'report', 'painel' } {
        $python = Join-Path $RepoRoot '.venv\Scripts\python.exe'
        if (!(Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Ambiente Python ARAY ausente; execute scripts/install.ps1.' }
        if ($Action -eq 'join') { Start-VexaStack }
        if ($Action -in 'join', 'leave', 'bot') {
            $blobPath = Join-Path $RepoRoot 'data\vexa-worker-token.dpapi'
            if (!(Test-Path -LiteralPath $blobPath -PathType Leaf)) { throw 'Credencial do worker ARAY não inicializada.' }
            $secure = ConvertTo-SecureString -String ([IO.File]::ReadAllText($blobPath).Trim())
            $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
            try { $env:ARAY_VEXA_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
            finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr); $secure.Dispose() }
        }
        $command = switch ($Action) {
            'join' { 'vexa-start' }
            'leave' { 'vexa-stop' }
            'bot' { 'vexa-status' }
            'tasks' { 'tasks' }
            'report' { 'report' }
            'painel' { 'painel' }
        }
        try {
            & $python -m aray_meeting $command @Arguments
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        } finally {
            Remove-Item Env:\ARAY_VEXA_API_KEY -ErrorAction SilentlyContinue
        }
    }
}
