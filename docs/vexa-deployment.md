# Implantação local do Vexa

## Arquitetura selecionada

O Vexa oficial v0.12.28 executa em uma distribuição WSL2 independente chamada `ARAY-Vexa`, baseada em Ubuntu 24.04. O Docker Engine e o Compose são instalados somente nessa distribuição. A distro padrão, Ubuntu-22.04 e o Docker Desktop não são alterados. O daemon permanece desativado depois da instalação e só inicia pelo script de operação, portanto o Vexa não inicia com o Windows.

As APIs publicadas usam a faixa local `280xx`, separada das portas já ocupadas no host. O MCP oficial é servido pelo gateway Vexa em `http://127.0.0.1:28056/mcp`; os serviços internos não devem ser publicados diretamente. O transcritor local usa Faster-Whisper/CTranslate2, modelo `base`, CPU e INT8, com dois threads e limites de CPU/memória por container. Áudio não é persistido por padrão; além de `RECORDING_ENABLED=false`, a configuração de diagnóstico `capture_signal` é explicitamente desativada e verificada antes de permitir a operação.

O `.env` e os tokens ficam dentro da distro; tokens necessários ao cliente Windows são protegidos com DPAPI no diretório ignorado `data/`. Não consulte nem copie esses valores. As chaves são separadas por escopo: o MCP recebe uma chave `bot`; o worker ARAY recebe `bot,tx` para buscar segmentos. A consulta de transcrições pelo Codex continua sujeita ao consentimento por reunião. Não envie texto ao Codex sem habilitar e confirmar o processamento externo.

## Instalação e operação

Pré-requisitos da instalação: WSL2 com Ubuntu 24.04 importada como `ARAY-Vexa`, Windows PowerShell e Codex CLI disponível. O instalador baixa o release Vexa fixado e gera segredos locais sem imprimi-los:

```powershell
cd C:\Users\Leonardo\Projects\ARAY-Meeting-Assistant
.\scripts\install-docker-aray-vexa.ps1
.\scripts\install-aray-vexa.ps1
```

O instalador usa as imagens oficiais do release, inicializa volumes persistentes e registra o servidor MCP Vexa no Codex. Não execute `docker compose down -v`; `scripts/aray-vexa.ps1 stop` preserva os volumes.

```powershell
.\scripts\aray-vexa.ps1 status
.\scripts\aray-vexa.ps1 start
.\scripts\aray-vexa.ps1 join -Arguments @('--url', 'https://teams.microsoft.com/l/meetup-join/...')
.\scripts\aray-vexa.ps1 tasks
.\scripts\aray-vexa.ps1 leave
.\scripts\aray-vexa.ps1 stop
```

Antes de `join`, confirme autorização para o bot participar e para a transcrição ser processada. O bot se identifica como `Codex - Assistente IA`, com câmera/microfone desligados, respeita o lobby e depende da aprovação do organizador e das políticas do tenant. Nenhuma reunião real é iniciada nos testes locais.

O ARAY worker consulta transcrições por REST incrementalmente e atualiza os relatórios/checkpoints em `reunioes/`. O MCP oficial é usado para ações/status de bots; não se presume a disponibilidade de WebSocket. As ferramentas MCP de captura exigem aprovação explícita pelo agente/operador.

## Persistência e ciclo de vida

O daemon Docker não é habilitado para iniciar automaticamente com a distro ou o Windows. Use `start` para iniciar Engine, containers e transcritor; Compose mantém a política de reinício dos containers enquanto o daemon estiver ativo. Use `stop` para encerrar os containers e o daemon, sem remover volumes. `status` não inicia serviços. A persistência após reinício é verificada por start/stop do stack e inspeção dos volumes sem apagá-los.

## Limites conhecidos e homologação

Vexa é um bot participante e depende de autorização, acesso externo aos serviços Microsoft Teams, aprovação no lobby e políticas do organizador/tenant. O self-hosted mantém transcrição e áudio de processamento local, mas a entrada/saída de mídia do Teams ocorre pela infraestrutura e rede necessárias ao bot. A sanitização de texto não torna seguro automaticamente o envio de dados corporativos ao Codex; esse caminho exige autorização específica. Nenhuma gravação persistente é desejada, mas o comportamento deve ser revalidado após atualizar o release.

Homologue primeiro com fixtures sintéticas e uma reunião autorizada dedicada. Não declare GO para reuniões reais até validar a política de gravação/diagnóstico, transcrição em português, recuperação do worker, limites de recursos e consentimento do tenant em reunião de homologação.
