param([Parameter(Mandatory=$true)][string]$Name)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Execute scripts/install.ps1 antes de iniciar.' }
Set-Location -LiteralPath $projectRoot
& $python -m aray_meeting start --name $Name
exit $LASTEXITCODE
