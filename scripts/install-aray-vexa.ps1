[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
# Sessões filhas do PowerShell 7 herdam um PSModulePath que impede o 5.1 de carregar módulos nativos.
if ($PSVersionTable.PSEdition -eq 'Desktop') { $env:PSModulePath = "$PSHOME\Modules" }
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Distro = 'ARAY-Vexa'
$LinuxProject = '/mnt/' + $RepoRoot.Substring(0, 1).ToLowerInvariant() + $RepoRoot.Substring(2).Replace('\', '/')
$VexaPath = '/opt/aray-vexa'

function Invoke-Wsl([string[]]$WslArgs) {
    $output = & wsl.exe -d $Distro -u root -- @WslArgs 2>&1
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        # Never forward installer output: make all may print its generated API key.
        throw "Operação na distro $Distro falhou (código $code). Nenhuma saída potencialmente sensível foi exibida."
    }
    return ,$output
}

function Save-DpapiSecret([string]$Name, [string]$Value) {
    if ([string]::IsNullOrWhiteSpace($Value)) { throw "Credencial $Name vazia; não foi persistida." }
    $directory = Join-Path $RepoRoot 'data'
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
    $path = Join-Path $directory "vexa-$Name-token.dpapi"
    $secure = ConvertTo-SecureString -String $Value -AsPlainText -Force
    try {
        $encrypted = ConvertFrom-SecureString -SecureString $secure
        [IO.File]::WriteAllText($path, $encrypted, [Text.UTF8Encoding]::new($false))
        $acl = Get-Acl -LiteralPath $path
        $acl.SetAccessRuleProtection($true, $false)
        foreach ($rule in @($acl.Access)) { [void]$acl.RemoveAccessRule($rule) }
        $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
        $rule = [Security.AccessControl.FileSystemAccessRule]::new(
            $sid, [Security.AccessControl.FileSystemRights]::FullControl,
            [Security.AccessControl.AccessControlType]::Allow
        )
        $acl.SetAccessRule($rule)
        Set-Acl -LiteralPath $path -AclObject $acl
    } finally {
        $secure.Dispose()
        $Value = $null
    }
}

$names = @(wsl.exe --list --quiet | ForEach-Object { ([string]$_).Replace([string][char]0, '').Trim() } | Where-Object { $_ })
if ($names -notcontains $Distro) { throw "A distro $Distro não está registrada. Importe Ubuntu 24.04 e instale Docker primeiro." }

Write-Output 'Preparando o Vexa v0.12.28 e o ambiente STT CPU local...'
Invoke-Wsl @('/usr/bin/bash', "$LinuxProject/scripts/wsl/setup-vexa.sh") | Out-Null

Write-Output 'Iniciando Docker isolado e implantando a stack; a chave inicial será capturada sem exibição...'
$workerBlob = Join-Path $RepoRoot 'data\vexa-worker-token.dpapi'
if (!(Test-Path -LiteralPath $workerBlob -PathType Leaf)) {
    Invoke-Wsl @('/usr/bin/systemctl', 'start', 'docker.service') | Out-Null
    $makeCommand = 'cd /opt/aray-vexa && make all PROJECT=aray-vexa SCOPES=bot,tx "COMPOSE=docker compose -p aray-vexa -f docker-compose.yml -f docker-compose.aray-limits.yml"'
    $makeOutput = Invoke-Wsl @('/usr/bin/bash', '-lc', $makeCommand)
    $makeText = ($makeOutput | ForEach-Object { [string]$_ }) -join "`n"
    $match = [regex]::Match($makeText, '(?m)^\s*API key\s*:\s*(vxa_(?:bot|tx)_[A-Za-z0-9_-]+)\s*$')
    if (!$match.Success) {
        throw 'Stack Vexa subiu, mas a chave bot,tx não foi localizada na saída capturada. A saída não foi exibida; a inicialização MCP/ARAY foi interrompida.'
    }
    Save-DpapiSecret 'worker' $match.Groups[1].Value
    $makeText = $null
    $makeOutput = $null
} else {
    Invoke-Wsl @('/usr/bin/bash', "$LinuxProject/scripts/wsl/start-vexa.sh") | Out-Null
}

Write-Output 'Gerando chave bot-only para o MCP do Codex...'
if (!(Test-Path -LiteralPath (Join-Path $RepoRoot 'data\vexa-mcp-token.dpapi') -PathType Leaf)) {
    $mintCommand = 'cd /opt/aray-vexa/deploy/compose; secret=$(grep "^ADMIN_TOKEN=" .env | cut -d= -f2-); export ADMIN_TOKEN="$secret" ADMIN_API_URL=http://127.0.0.1:28057 SCOPES=bot; unset secret; for attempt in 1 2 3 4 5 6 7 8 9 10; do if token=$(./bin/provision-token 2>/dev/null); then printf "%s" "$token"; unset token; exit 0; fi; sleep 3; done; exit 1'
    $mintOutput = Invoke-Wsl @('/usr/bin/bash', '-lc', $mintCommand)
    $mcpToken = (($mintOutput | ForEach-Object { [string]$_ }) -join '').Trim()
    if ($mcpToken -notmatch '^vxa_bot_[A-Za-z0-9_-]+$') {
        throw 'A chave MCP bot-only não foi gerada corretamente; nenhum valor foi exibido.'
    }
    Save-DpapiSecret 'mcp' $mcpToken
    $mcpToken = $null
    $mintOutput = $null
}

Write-Output 'Subindo transcrição local base/CPU INT8...'
$composeStt = '/usr/bin/docker compose --env-file /opt/aray-vexa/deploy/compose/.env -p aray-vexa-stt -f /opt/aray-vexa/deploy/transcription/docker-compose.cpu.yml -f /opt/aray-vexa/deploy/transcription/docker-compose.transcription-aray.yml up -d --build --wait --wait-timeout 600'
Invoke-Wsl @('/usr/bin/bash', '-lc', $composeStt) | Out-Null

$disableSignal = "$LinuxProject/scripts/wsl/disable-capture-signal.sh"
Invoke-Wsl @('/usr/bin/bash', $disableSignal) | Out-Null

# "codex mcp add -c" não persiste o helper; a chave é gravada na seção do servidor em config.toml.
$mcpHelper = Join-Path $RepoRoot 'scripts\vexa-mcp-headers.ps1'
& codex mcp add vexa --url http://127.0.0.1:28056/mcp
if ($LASTEXITCODE -ne 0) { throw 'A instalação concluiu, mas a configuração Codex MCP falhou.' }
$codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
$codexConfig = Join-Path $codexHome 'config.toml'
$helperLine = "http_headers_helper = 'powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File `"$mcpHelper`"'"
$lines = [Collections.Generic.List[string]][IO.File]::ReadAllLines($codexConfig)
$section = $lines.IndexOf('[mcp_servers.vexa]')
if ($section -lt 0) { throw 'Seção [mcp_servers.vexa] não encontrada na configuração do Codex.' }
for ($n = $section + 1; $n -lt $lines.Count -and !$lines[$n].StartsWith('['); $n++) {
    if ($lines[$n] -match '^\s*(http_headers_helper|bearer_token_env_var)\s*=') { $lines.RemoveAt($n); $n-- }
}
$lines.Insert($section + 1, $helperLine)
[IO.File]::WriteAllLines($codexConfig, $lines, [Text.UTF8Encoding]::new($false))

Write-Output 'Instalação concluída. As chaves foram criptografadas por DPAPI e protegidas por ACL do usuário; nenhum segredo foi exibido.'
