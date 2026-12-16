$ErrorActionPreference = 'Stop'
$secretPath = Join-Path $PSScriptRoot '..\data\vexa-mcp-token.dpapi'
$secretPath = [IO.Path]::GetFullPath($secretPath)
if (!(Test-Path -LiteralPath $secretPath -PathType Leaf)) {
    [Console]::Error.WriteLine('Credencial MCP local não inicializada.')
    exit 1
}

$encrypted = [IO.File]::ReadAllText($secretPath).Trim()
$secure = ConvertTo-SecureString -String $encrypted
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    [Console]::Out.Write((@{ Authorization = "Bearer $token" } | ConvertTo-Json -Compress))
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    $token = $null
    $secure.Dispose()
}
