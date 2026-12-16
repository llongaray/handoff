# Instalação

## Requisitos

- Windows 10 build 20348+ / Windows 11 para o process-loopback do backend escolhido; esta máquina executa Windows 11 build 26300.
- Python 3.11 ou superior; o instalador usa `python` encontrado no PATH para criar somente `.venv` no projeto. Python 3.14 será mantido se Faster-Whisper/CTranslate2 instalarem e importarem corretamente.
- Git local para histórico; Codex CLI instalado e autenticado somente se o operador optar pela análise externa.
- Saída de áudio e microfone acessíveis ao usuário. Não é necessário instalar FFmpeg para o fluxo PCM em memória.

## Passos

```powershell
cd C:\Users\Leonardo\Projects\ARAY-Meeting-Assistant
.\scripts\install.ps1
.\.venv\Scripts\Activate.ps1
meeting doctor
```

O ambiente virtual, pacotes, cache e pesos ficam dentro da pasta local do projeto. A primeira execução de `meeting benchmark` ou transcrição sem modelo local pode baixar os pesos públicos do Faster-Whisper para `models/`.

Para definir opções locais, edite `config/meeting.toml`, ignorado pelo Git. A cópia inicial vem de `config/meeting.example.toml`. Não armazene credenciais nesse arquivo.

## Verificação

`meeting doctor` importa as dependências, consulta permissões de áudio sem abrir streams e reporta a sessão do Codex sem exibir valores de autenticação. `meeting devices` enumera dispositivos e processos sem capturar som. `meeting simulate` produz relatórios usando conteúdo fictício.
