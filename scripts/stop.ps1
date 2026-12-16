$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Execute scripts/install.ps1 antes de usar.' }
Set-Location -LiteralPath $projectRoot
& $python -m aray_meeting stop
exit $LASTEXITCODE
