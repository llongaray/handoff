# Avaliação do Vexa e projetos relacionados

Consulta realizada em 16/12/2026. A configuração selecionada é a linha estável `v0.12.28`; a linha `v0.13.1` é pré-lançamento e não foi selecionada.

## Decisão

Vexa é a opção principal. É Apache-2.0, ativo, suporta bot visível no Teams, transcript REST e WebSocket, MCP e self-host. Para este projeto, o Compose completo atende melhor que o Vexa Lite porque publica `/mcp` e aceita a unidade STT CPU selecionável. O cliente ARAY usa REST polling como caminho primário; o WebSocket não é requisito do fluxo.

Vexa Lite reúne serviços em um contêiner, mas exige sidecars Postgres e storage, usa tela X virtual e limita-se a uma sessão de bot por display compartilhado. Seu MCP não está incluído. O STT CPU documentado no Lite é `faster-whisper tiny.en`, inglês somente, explicitamente indicado para experimentação e não para reuniões reais. Portanto, não atende sozinho ao uso em português.

O Compose inclui API gateway, APIs de administração/reunião/agentes, MCP, runtime, Valkey, Postgres, storage e contêiner de bot por reunião. O bot precisa ser construído a partir do código fonte (`make bot`); a documentação avisa que a imagem `vexaai/vexa-bot:dev` é antiga/incompatível. A unidade CPU `deploy/transcription/docker-compose.cpu.yml` usa Faster-Whisper/CTranslate2, CPU e INT8. A orientação de release é `small` em cerca de 4–6 vCPU; `medium` pode não acompanhar áudio em tempo real. O equipamento possui 4 núcleos físicos e 8 lógicos, então não há margem comprovada para `small` com Teams e demais apps. `base`/`tiny` são candidatos a benchmark, não garantias de qualidade ou latência.

## Privacidade e segurança

- A criação do bot deve enviar `recording_enabled=false`; a implantação também deve definir `RECORDING_ENABLED=false`, pois o padrão do Vexa permite gravação.
- O STT deve apontar ao contêiner CPU local (`TRANSCRIPTION_SERVICE_URL` e token local). O serviço hospedado não será configurado.
- A URL da reunião transita até o Vexa self-hosted e o bot conecta-se ao Teams pela rede. A transcrição passa pela API local; apenas o usuário poderá habilitar análise externa Codex.
- `/mcp` e APIs devem ficar em loopback; não publicar na rede. Ativar firewall/restrição de egress quando a topologia local o permitir. O bot precisa de conectividade de saída aos serviços Teams.
- Vexa declara que seus agentes são não confiáveis e que egress dos workers é permitido por padrão no Compose; ARAY não usa esses agentes para analisar a reunião.
- A política publicada relata duas advisories históricas para versões `<=0.10.0-260419-1140`: SSRF em webhook (moderada) e endpoint interno de transcrição sem autenticação (alta), ambas com correção em `0.10.0-260419-1910`. O alvo `0.12.28` é posterior, mas a implantação ainda requer revisão do release e configuração segura. Não foi executado scanner de dependências/containers, pois nenhum ambiente Vexa foi implantado.
- O Vexa documenta lacunas: criptografia em repouso não fornecida pelo app, agentes com egress aberto por padrão, controle no meio da reunião não ligado no open-core e instalação air-gap sem validação. Para ARAY, parar o bot é suportado; pausa/remuneração no meio da chamada não está implementada no core público.

## Referências complementares

- **Quorum** (Apache-2.0) se descreve como servidor MCP de reunião construído sobre Vexa, com uma release indicada como `v0.2.2`. É útil como referência de usabilidade MCP, mas duplicaria a interface oficial do Vexa e não entrega a persistência/relatórios ARAY. Não foi incorporado.
- **AgentVoice** é Apache-2.0, mas o README o classifica como lançamento inicial e depende de Claude API, Deepgram, ElevenLabs, Recall.ai e túnel público HTTPS. Isso conflita com a exigência de não enviar áudio a transcritor externo e com a redução de serviços; não foi incorporado.

## Ambiente e homologação

- Windows 11 Pro Education 10.0.26300 x64. CPU Ryzen 3 5400U (4C/8T), RAM 16 GB, Radeon integrada (sem GPU dedicada para esse workload).
- Python local do projeto: 3.14. Faster-Whisper 1.2.1/CTranslate2 4.9.3 compatíveis com PyAV 18.1.1 após o limite `av<19` já registrado no `pyproject.toml`.
- WSL Ubuntu 22.04.5 em execução, daemon Docker Engine 23.0.3/Compose 2.6.0 validado e em uso por outros projetos. O `make all` oficial do Vexa recusa Engine <26. Docker Desktop Windows não foi utilizado; nenhum componente global ou configuração do Teams foi atualizado.
- Nenhuma reunião real foi iniciada. Nenhum áudio ou transcrição foi enviado a serviço hospedado ou ao Codex durante os testes.
- A suíte ARAY passou com 17 testes sintéticos; sem serviço Vexa ativo, o adaptador ainda não tem homologação HTTP de ponta a ponta. Faster-Whisper `base` CPU INT8 foi medido em 10 segundos de fala sintética: RTF 0,134, 25,0% do CPU total e pico de working set de 285,7 MB no processo; uma execução, não benchmark do Vexa em container nem medida sustentada.

## Fontes oficiais

- [Vexa — código, licença e releases](https://github.com/Vexa-ai/vexa)
- [Vexa — releases](https://github.com/Vexa-ai/vexa/releases)
- [Vexa — deployment Compose](https://docs.vexa.ai/deployment)
- [Vexa — Lite](https://docs.vexa.ai/deployment-lite)
- [Vexa — Teams transcript API](https://docs.vexa.ai/how-to/microsoft-teams-transcript-api)
- [Vexa — MCP](https://docs.vexa.ai/vexa-mcp)
- [Vexa — segurança](https://docs.vexa.ai/security-compliance)
- [Vexa — advisories](https://github.com/Vexa-ai/vexa/security/advisories)
- [Quorum](https://github.com/hivecommons/quorum)
- [AgentVoice](https://github.com/zGenticAI/AgentVoice)
