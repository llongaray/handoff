# Utilização

## Simulação segura

```powershell
meeting simulate
meeting report
meeting tasks
```

O cenário inclui hipótese e causa confirmada, decisão aprovada, tarefa atribuída a Leonardo com prazo/prioridade/dependência e tarefa de outro participante. Nenhum áudio é capturado e nenhuma chamada ao Codex ocorre.

## Reunião autorizada

1. Verifique com `meeting devices` se o Teams e os endpoints aparecem.
2. Confirme a autorização dos participantes e abra uma segunda janela do PowerShell para controles.
3. Inicie `meeting start --name "Nome da reunião"` e responda `s` à confirmação local.
4. Mantenha o terminal visível durante a captura. O painel mostra canal, transcrição, segmentos, CPU/RAM, filas e estado do Codex.
5. Na segunda janela, use `meeting status`, `meeting pause`, `meeting resume` ou `meeting stop`.

O áudio remoto é mixado pelo Teams e não oferece identificação confiável por participante; o rótulo é genérico. O áudio local vem do microfone independente.

## Arquivos e comandos

Cada reunião cria diretório em `reunioes/` com transcrição, relatório, resumo, decisões, pendências, responsáveis, tarefas locais, riscos, incidentes, timeline, metadados e checkpoint. São dados locais ignorados pelo Git.

Comandos: `meeting start|pause|resume|status|stop|devices|config|report|tasks|doctor|history|simulate|benchmark`. Codex requer `codex_enabled` e `external_processing_authorized` habilitados em configuração local.

## Painel de acompanhamento

```powershell
.\scripts\aray-vexa.ps1 painel                  # atualiza a cada 5 s; Ctrl+C sai
.\scripts\aray-vexa.ps1 painel --linhas 0       # sem mostrar as falas (tela compartilhada)
.\scripts\aray-vexa.ps1 painel --uma-vez
```

Somente leitura: mostra ambiente, RAM livre, bot, worker, modo, contagens e últimas falas. Sair do painel não encerra a reunião.
