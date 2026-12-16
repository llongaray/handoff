# Benchmark local Faster-Whisper

Executado com áudio sintético; não representa homologação de captura real.

```json
{
  "model": "base",
  "compute_type": "int8",
  "cpu_threads": 2,
  "synthetic_audio_seconds": 10.0,
  "load_seconds": 1.2359680000226945,
  "inference_seconds": 1.3421365999965928,
  "real_time_factor": 0.13421365999965928,
  "process_cpu_percent_of_total": 25.029696628609393,
  "peak_working_set_mb": 285.67578125,
  "system_logical_processors": 8,
  "transcript_from_synthetic_voice": "O PostgreSQL do sistema SIGA atingiu o limite do pull de conexão S. Mariana solicitou ao Leonardo revisar a ca...",
  "accuracy_measured": false,
  "note": "Fala sintética Windows SAPI pt-BR, processada localmente e removida ao final."
}
```
