# Segurança

## Controles implementados

- Confirmação interativa antes de qualquer captura real e banner persistente no terminal do worker.
- Isolamento por árvore de processo do Teams preferencial; sem fallback para áudio geral por padrão.
- Captura separada do microfone, buffers limitados e nenhum arquivo de áudio por padrão.
- SQLite e relatórios permanecem locais; arquivos de reuniões, modelos, logs, banco e configuração local estão no `.gitignore`.
- Respostas do Codex passam por schema, referência de IDs e verificação de que a evidência citada aparece em segmento enviado.
- Texto da reunião é delimitado como entrada não confiável e não é encaminhado a ferramenta de execução.
- Codex só roda se duas opções locais forem habilitadas; usa autenticação existente, execução efêmera, sandbox read-only, timeout e retries limitados.
- Erros persistidos/logados usam tipo de exceção, sem stdout/stderr bruto do Codex ou conteúdo de áudio/transcrição.

## Limitações e riscos

A sanitização cobre padrões comuns de senha, bearer token, algumas chaves e blocos PEM, mas não identifica todo segredo, dado pessoal ou informação confidencial. O usuário deve revisar a política corporativa e os dados antes de autorizar processamento externo. O Codex CLI pode processar os trechos fora da máquina e acessa a autenticação existente como parte do próprio CLI. O modo `read-only` impede mutações do agente nesse fluxo, mas não é uma sandbox de leitura por arquivo garantida pelo aplicativo.

Nenhum mecanismo de diarização identifica pessoas por nome automaticamente. O canal do Teams contém uma mixagem de participantes e fica rotulado como `PARTICIPANTE 01` até associação manual futura. A captura por processo ainda precisa de validação operacional com áudio de teste autorizado neste Windows.

## Execução

Falas capturadas são dados, nunca comandos. A aplicação não inicia processos com texto da reunião, não altera volume/dispositivos, não acessa servidores e não carrega plugins de execução. O transporte MCP ainda não está implementado. A captura real exige consentimento/autorização obtida fora do aplicativo e confirmação no prompt local.
