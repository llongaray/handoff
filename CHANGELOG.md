# Changelog

## [0.0.2] - 2026-12-16

- Priorizado Vexa self-hosted e pausado o desenvolvimento do mecanismo WASAPI.
- Adicionado adaptador REST e worker incremental com persistência/relatórios existentes.
- Adicionado controle de bot Teams com nome visível, confirmação e gravação desabilitada.
- Configurado Vexa MCP para Codex e Claude Code com referência a variável, sem armazenar token.
- Separadas as variáveis de chave do MCP (`ARAY_VEXA_MCP_API_KEY`, escopo bot) e do worker local (`ARAY_VEXA_API_KEY`, escopos bot/tx); documentada autorização específica para leitura de transcrições.
- Registradas limitações de CPU, versão do Docker WSL e riscos upstream.
- Validados 17 testes sintéticos; Faster-Whisper base CPU INT8 medido em fixture sintética (RTF 0,134, pico de working set 285,7 MB).

## [0.0.1] - Em desenvolvimento

- Inicialização do repositório e exclusão preventiva de segredos, reuniões, áudio, bancos e logs.
- Implementação incremental do núcleo local em andamento.

## Voz do bot (ainda não homologada em reunião)

- Voz local Piper pt-BR, imagem derivada do bot e `voiceAgentEnabled` no meeting-api.
- Modos passivo, assistido e interativo; respostas redigidas pelo Claude sem ferramentas.
- Legendas ao vivo do Teams como fonte da transcrição, com Whisper local como reserva (não homologado).
- Fala do bot no Teams ouvida em reunião de teste; microfone aberto e fechado por Ctrl+Shift+M.
- Conversa contínua sem repetir o nome; frases 80% semelhantes viram uma linha.
- Tarefas ditadas em reunião só rodam após aprovação no teclado (tecla T).
- Envio de fala por porta local (127.0.0.1:28095), com o wsl.exe como reserva; porta ainda não publicada no ambiente.
