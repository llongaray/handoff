param([Parameter(Mandatory=$true)][string]$OutputPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice = $synth.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -eq 'pt-BR' } | Select-Object -First 1
    if (-not $voice) { throw 'Não há voz SAPI pt-BR instalada.' }
    $synth.SelectVoice($voice.VoiceInfo.Name)
    $synth.Rate = 0
    $synth.Volume = 100
    $synth.SetOutputToWaveFile($OutputPath)
    $phrase = 'O PostgreSQL do sistema SIGA atingiu o limite do pool de conexões. Mariana solicitou ao Leonardo revisar a capacidade até amanhã.'
    $synth.Speak((($phrase + ' ') * 12))
    $synth.SetOutputToNull()
}
finally {
    $synth.Dispose()
}
