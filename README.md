# ARAY Meeting Assistant V0.01

Assistente local para reuniões autorizadas do Microsoft Teams. A integração prioritária usa um bot Vexa visível na lista de participantes, com Faster-Whisper/CTranslate2 hospedados localmente e relatórios incrementais Markdown/SQLite. WASAPI permanece como alternativa de captura; seu desenvolvimento está suspenso nesta etapa.

> **Estado atual: NO-GO para reunião real.** O adaptador REST e o worker foram exercitados com fixtures sintéticas, mas a implantação Vexa está bloqueada: o Docker Engine do WSL é 23.0.3 e o release Compose atual do Vexa requer >=26. Não houve captura real.

## Instalação rápida

Em PowerShell, na raiz do projeto:

```powershell
.\scripts\install.ps1
```

O script cria `.venv`, instala as dependências locais e copia `config/meeting.example.toml` para `config/meeting.toml` se ainda não existir. Ele não instala FFmpeg: Faster-Whisper usa PyAV para decodificar e a captura trabalha com PCM em memória.

## Comandos

```powershell
.\.venv\Scripts\Activate.ps1
meeting doctor
meeting devices
meeting simulate
meeting benchmark --seconds 20
meeting start --name "Revisão técnica SIGA"
```

`meeting start` pede confirmação explícita de que a reunião está autorizada. A captura permanece em primeiro plano e mostra estado e métricas no terminal. Em outra janela, `meeting status`, `meeting pause`, `meeting resume` e `meeting stop` controlam a reunião ativa. Digitar apenas `meeting` abre a CLI interativa.

`meeting simulate` gera um conjunto fictício de falas e relatórios, sem tocar em dispositivos de áudio. `meeting benchmark` carrega Faster-Whisper `base` CPU INT8 e usa áudio sintético sem fala; não mede precisão linguística.

Para o fluxo Vexa (depois de implantar o self-hosted), defina `ARAY_VEXA_API_KEY` somente no ambiente da sessão e use `meeting vexa-start --url <URL-TEAMS> --title <TÍTULO>`. O bot aparece com `Codex - Assistente IA`, gravação de áudio desligada, e aguarda aprovação no lobby. `meeting vexa-status`, `meeting tasks` e `meeting vexa-stop` acompanham o fluxo. Veja [avaliação e limites do Vexa](docs/vexa-evaluation.md) e [runbook de implantação](docs/vexa-deployment.md).

## Privacidade

- Nenhum áudio é armazenado permanentemente por padrão.
- Transcrição roda localmente; modelos são baixados uma vez para `models/` quando necessários.
- Codex fica desabilitado por padrão. Para habilitá-lo, configure `codex_enabled = true` **e** `external_processing_authorized = true` em `config/meeting.toml`, depois avalie a política corporativa. A sanitização automática não garante remoção de todos os dados sensíveis.
- Não há upload automático de relatórios. O conteúdo da reunião nunca autoriza executar comandos.

Veja [INSTALLATION.md](INSTALLATION.md), [USAGE.md](USAGE.md), [SECURITY.md](SECURITY.md) e [PRIVACY.md](PRIVACY.md).
