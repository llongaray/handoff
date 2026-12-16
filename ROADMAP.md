# Roadmap

## V0.01 — núcleo local

- [x] Repositório, configuração local e exclusões preventivas no Git.
- [x] SQLite, checkpoint e geração atômica dos relatórios.
- [x] CLI de status/controle e cenário sintético reproduzível.
- [x] Adaptador WASAPI por processo e microfone, sujeito a validação física autorizada.
- [x] Faster-Whisper local com `base`, CPU `int8` e 2 threads por padrão.
- [x] Integração Codex opt-in, schema, limite de contexto, fila/retry.
- [ ] Homologar captura/transcrição com áudio de teste autorizado e registrar benchmark real.

## Próximas versões

- MCP STDIO local sobre os mesmos serviços, com captura iniciada apenas após confirmação explícita.
- Associação manual de nomes e diarização opcional, após medir custo e erros de atribuição.
- Melhorias de VAD, detecção de dispositivo removido e hot-swap verificado.
- Benchmark com áudio de fala sintético/licenciado para WER e critérios de qualidade.
- Integrações Microsoft/Teams apenas após APIs oficiais e consentimento apropriado.
