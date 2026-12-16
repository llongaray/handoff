$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot

$pythonCommand = Get-Command python -ErrorAction Stop
$pythonVersion = & $pythonCommand.Source -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
$versionParts = $pythonVersion.Split('.')
$minor = [int]$versionParts[1]
if ([int]$versionParts[0] -ne 3 -or $minor -lt 11) {
    throw "Python 3.11 ou superior é necessário. Detectado: $pythonVersion"
}

$venvPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    & $pythonCommand.Source -m venv (Join-Path $projectRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível criar o ambiente virtual local.' }
}

$localConfig = Join-Path $projectRoot 'config\meeting.toml'
if (-not (Test-Path -LiteralPath $localConfig)) {
    Copy-Item -LiteralPath (Join-Path $projectRoot 'config\meeting.example.toml') -Destination $localConfig
}

foreach ($folder in @('data','logs','models','reunioes')) {
    $folderPath = Join-Path $projectRoot $folder
    if (-not (Test-Path -LiteralPath $folderPath)) { New-Item -ItemType Directory -Path $folderPath | Out-Null }
}

& $venvPython -m pip install --disable-pip-version-check --no-input -e .
if ($LASTEXITCODE -ne 0) {
    throw "A instalação falhou no Python $pythonVersion. Consulte INSTALLATION.md; use Python 3.12/3.13 local somente se a incompatibilidade for confirmada."
}
& $venvPython -m pip check
if ($LASTEXITCODE -ne 0) { throw 'pip check encontrou dependências incompatíveis.' }
Write-Host "ARAY Meeting Assistant instalado no ambiente $venvPython"
Write-Host 'Nenhum modelo foi baixado e nenhum dispositivo de áudio foi aberto.'
Write-Host 'Ative o ambiente com: .\.venv\Scripts\Activate.ps1'
