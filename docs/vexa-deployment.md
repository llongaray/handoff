# Implantação local do Vexa

## Opção selecionada

Usar Docker Compose completo do release estável Vexa `v0.12.28`, não `latest`, não o Lite e não a linha alpha `v0.13.1`. O Compose é necessário para o MCP oficial e para configurar um backend STT CPU independente, com Faster-Whisper/CTranslate2 local.

O Vexa Lite tem menor número de serviços, porém não publica MCP e seu STT CPU incluído é `tiny.en` apenas em inglês, declarado para teste. O Compose exige Docker Engine 26 ou mais recente. O cliente Windows 29.9.3 satisfaz a versão quando seu daemon estiver iniciado; o Docker do Ubuntu WSL é 23.0.3 e é incompatível. Não atualizar esses componentes por este guia.

## Instalação, após autorizar a criação dos segredos locais

O instalador oficial `make all` cria `.env` com segredos internos e imprime a chave inicial do Vexa. Esses valores são credenciais: não copiá-los para o Git, documentação, logs nem para a linha de comando. A chave de API Vexa deve ser inserida na variável `ARAY_VEXA_API_KEY` apenas no processo do Codex/Claude que for usar o MCP.

Use somente a distribuição Ubuntu WSL já instalada, conectando ao daemon Docker que já existe nela. Não inicie Docker Desktop nem reinicie o daemon WSL, pois ele pode servir outros projetos. O Engine atual da WSL é 23.0.3 e o Compose 2.6.0; o próprio `make all` do Vexa recusa Engine abaixo de 26 por depender de `VolumeOptions.Subpath`. Portanto, os comandos abaixo só podem ser executados após disponibilizar um Engine compatível em ambiente isolado e autorizado; não atualize o daemon compartilhado como parte deste guia.

```powershell
wsl.exe -d Ubuntu-22.04 -- env DOCKER_HOST=unix:///var/run/docker.sock /usr/bin/docker version
```

Depois de aprovada e validada uma instalação compatível e isolada:

```powershell
cd /mnt/c/Users/Leonardo/Projects/ARAY-Meeting-Assistant/vendor/vexa
make bot
make all
```

Antes de subir, revisar `deploy/compose/.env.example` e configurar em `deploy/compose/.env`:

- `IMAGE_TAG=v0.12.28` e imagem do bot compatível com essa versão;
- `RECORDING_ENABLED=false`;
- unidade STT local, nunca o endpoint hospedado;
- token gerado localmente para proteger o endpoint STT;
- `TRANSCRIPTION_MODEL`/modelo compatível com o backend local;
- segredos internos fortes e distintos, gerados pelo instalador, sem valores públicos padrão.

O release documenta `deploy/transcription/docker-compose.cpu.yml`. Seu `MODEL_SIZE` inicial é `small`, `DEVICE=cpu`, `COMPUTE_TYPE=int8`, `CPU_THREADS=0`; o comentário do release diz que `small` acompanhou tempo real em aproximadamente 4–6 vCPU, e que modelos maiores não acompanham o tempo real em CPU modesta. Na máquina atual, reduzir threads e avaliar `base`/`tiny` com fala sintética antes de qualquer uso. Um benchmark de `small` não deve competir com o Teams em uma reunião real sem homologação.

Após validar os arquivos e confirmar `RECORDING_ENABLED=false` e o STT local, iniciar a unidade CPU e o Compose conforme o README versionado pelo upstream. Verificar a saúde em `http://127.0.0.1:18056/health`, a resposta de tools MCP em `/mcp` e o backend STT `http://127.0.0.1:8083/health`. Não executar a chamada `make probe` padrão sem trocar o alvo por fixture: o probe de upstream pode chamar uma reunião real/URL e não será usado nesta homologação.

## MCP Codex / Claude Code

- Crie uma chave `bot` exclusiva para uso interativo no Codex/Claude, pois a documentação Vexa especifica que `/mcp` aceita `bot` ou `tx` e que as rotas de transcrição exigem `tx`. A chave bot-only limita o acesso ao conteúdo via MCP, mas isso deve ser confirmado após implantação e revisão dos tools da versão instalada. Use `ARAY_VEXA_MCP_API_KEY` para essa chave.
- O worker local ARAY precisa consultar transcrições e usa outra chave com escopos `bot,tx`, guardada apenas no ambiente como `ARAY_VEXA_API_KEY`. A autorização para operar bots pelo MCP não implica autorização para consultar a transcrição; obtenha consentimento específico por reunião antes de qualquer acesso ao texto pelo agente.
- Codex está configurado em escopo do usuário para `http://127.0.0.1:18056/mcp`; abra nova sessão depois de disponibilizar a variável do MCP. Claude Code tem `.mcp.json` de projeto e solicita aprovação no primeiro uso.

## Operação ARAY

```powershell
$env:ARAY_VEXA_API_KEY = '<chave local fornecida pela instalação Vexa>'
.\.venv\Scripts\python.exe -m aray_meeting vexa-start --url 'https://teams.microsoft.com/l/meetup-join/...'
.\.venv\Scripts\python.exe -m aray_meeting vexa-status
.\.venv\Scripts\python.exe -m aray_meeting tasks
.\.venv\Scripts\python.exe -m aray_meeting vexa-stop
```

`vexa-start` exige confirmação de autorização do usuário/organizador, envia o bot com nome visível, pede transcrição e explicitamente desabilita gravação. O serviço não altera câmeras/microfones locais e o bot aguarda o lobby. O worker ARAY roda separado, persiste somente segmentos confirmados, atualiza os Markdown e se recupera com polling REST e backoff limitado. O endpoint `/ws` não foi presumido pelo cliente ARAY.

Codex permanece desligado na configuração padrão. Se as duas permissões de processamento externo forem habilitadas, o operador também deve confirmar o envio do texto daquela reunião; não enviar áudio.

## Situação desta máquina

O daemon Docker existente na WSL está ativo, mas é Engine 23.0.3 e incompatível com o requisito >=26 do Vexa. Docker Desktop não foi iniciado, componentes globais não foram atualizados, e nenhum container foi criado. Não foi feito `make all`, build de contêineres, geração de credenciais ou início de bot. Portanto, os comandos acima são um runbook, não uma implantação concluída. A instalação depende de um ambiente isolado compatível e autorização para criar segredos locais do Vexa.
