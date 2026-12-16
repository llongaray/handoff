[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$distro = 'ARAY-Vexa'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$scriptPath = '/mnt/' + $repoRoot.Substring(0, 1).ToLowerInvariant() + $repoRoot.Substring(2).Replace('\', '/') + '/scripts/wsl/install-docker.sh'

$names = @(wsl.exe --list --quiet | ForEach-Object { ([string]$_).Replace([string][char]0, '').Trim() } | Where-Object { $_ })
if ($names -notcontains $distro) { throw "A distro $distro não está registrada; nenhuma instalação de Docker executada." }

Write-Output 'Instalando Docker Engine e Compose oficiais somente dentro de ARAY-Vexa...'
& wsl.exe -d $distro -u root -- /usr/bin/bash $scriptPath
if ($LASTEXITCODE -ne 0) { throw "A instalação do Docker na distro isolada falhou (código $LASTEXITCODE)." }

$engine = & wsl.exe -d $distro -u root -- /usr/bin/docker --version
if ($LASTEXITCODE -ne 0) { throw 'O cliente Docker isolado não respondeu após a instalação.' }
$compose = & wsl.exe -d $distro -u root -- /usr/bin/docker compose version --short
if ($LASTEXITCODE -ne 0) { throw 'Docker Compose não respondeu após a instalação.' }
Write-Output "ARAY-Vexa: $engine; Compose $compose. O serviço inicia somente quando a distro isolada é aberta; ARAY-Vexa não é iniciada no boot do Windows."
