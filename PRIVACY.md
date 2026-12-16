# Privacidade

- O aplicativo só captura depois de uma confirmação interativa para aquela reunião.
- A fonte primária é process-loopback da árvore do Teams. Se habilitado manualmente, o fallback WASAPI captura todo o áudio que passa pela saída escolhida.
- Microfone e Teams são processados em canais distintos. Nenhum stream é enviado ao Teams.
- Áudio existe somente em buffers limitados de memória; os arquivos temporários de captura não são habilitados.
- Transcrição é local. Os pesos públicos do modelo podem ser baixados para `models/faster-whisper/`; nenhum áudio acompanha esse download.
- O banco, transcrições e relatórios são locais. A retenção de relatórios e transcrições está habilitada por padrão; apague a reunião localmente quando a política de retenção exigir.
- Codex externo está desabilitado por padrão. Ativá-lo é uma decisão do operador e pode enviar segmentos sanitizados, resumo, decisões e tarefas para processamento externo.
- Não existe envio automático de relatórios, telemetria ou integração com Graph/Teams.

A sanitização é heurística e pode falhar. O consentimento para gravar/transcrever participantes deve ser providenciado conforme a política aplicável antes da captura.
