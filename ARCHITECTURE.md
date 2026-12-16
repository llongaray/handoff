# Arquitetura

```mermaid
flowchart LR
  CLI[CLI visível] --> VC[Cliente REST Vexa]
  MCP[Codex MCP / Claude MCP] --> VX[Vexa self-hosted]
  VC --> VX
  VX --> BOT[Bot Teams visível]
  BOT --> STT[Faster-Whisper / CTranslate2 local CPU INT8]
  STT --> API[Transcript REST local]
  API --> WORKER[Worker de polling independente]
  WORKER --> DB[(SQLite WAL)]
  DB --> MD[Relatórios Markdown atômicos]
  DB --> JOBS[Fila persistente de análise]
  JOBS --> CODEX[Codex CLI opcional]
  CODEX --> DB
  ALT[WASAPI local alternativo] -. legado preservado .-> RUN[Runtime WASAPI]
```

## Limites entre módulos

- `capture.py`: enumera alvos sem abrir streams; captura árvores de processos e microfone em buffers voláteis. O adaptador pode ser substituído por outra implementação WASAPI.
- `transcription.py`: contrato `transcribe(samples)`; carrega o modelo somente quando necessário e limita CPU a duas threads por padrão.
- `storage.py`: SQLite local com WAL, transações curtas, segmentos idempotentes, checkpoint, fila de análise e solicitações de controle.
- `reports.py`: Markdown/JSON derivado do banco, arquivos temporários no mesmo diretório e `os.replace` atômico.
- `analysis.py`: Codex opt-in, prompt de dados não confiáveis, sanitização, schema, validação das referências de evidência e retries controlados.
- `runtime.py`: lock de instância, filas, threads, estado visível e recuperação de reuniões interrompidas.
- `vexa.py`: cliente REST com validação de URL Teams, segredo via variável de ambiente, gravação explicitamente desligada e consumo apenas de segmentos confirmados.
- `vexa_worker.py`: worker desacoplado que busca segmentos novos, salva em SQLite, atualiza Markdown, programa a fila incremental de análise e finaliza após saída do bot.

Os caminhos do banco e relatórios são resolvidos sob a raiz do projeto. Áudio não é gravado; a fila é limitada para evitar consumo crescente de memória. O loopback geral permanece desativado por padrão e só pode ser habilitado explicitamente, com aviso de que sons de outros aplicativos podem ser incluídos.

## Estado das extensões

O MCP remoto oficial do Vexa está configurado para Codex em escopo do usuário (variável `ARAY_VEXA_API_KEY`) e para Claude Code no projeto, mas depende de um Vexa local ativo. A identificação por interlocutor usa os rótulos retornados pelo Vexa; aliases manuais podem ser configurados. A pausa do bot durante uma chamada não está disponível na API open-core atual. WASAPI fica preservado como alternativa, sem prioridade nesta integração.
