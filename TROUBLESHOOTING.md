# Solução de problemas

## Teams não aparece em `meeting devices`

O catálogo de aplicativos de áudio pode listar somente processos com sessão WASAPI visível. Feche/reabra o Teams e consulte de novo. O comando consulta PIDs/nomes, mas não inicia captura. Se houver mais de uma raiz de processo, a captura agrega essas árvores; confirme no teste autorizado.

## Nenhum microfone listado

Confirme fisicamente a conexão e habilitação do endpoint nas configurações do Windows e execute `meeting devices` novamente. O aplicativo não altera dispositivos padrão. Nesta inspeção, o backend reportou zero entradas e os endpoints Logi apareceram como `Unknown`; por isso a captura do microfone não está homologada.

## Modelo não baixa ou não carrega

Verifique rede para download dos pesos públicos apenas no momento de instalação do modelo. Depois que estiver em `models/faster-whisper/`, configure `local_files_only = true` para manter execuções offline. Não coloque áudio corporativo em serviços de transcrição.

## Codex indisponível

Com Codex desabilitado, a transcrição e os relatórios locais continuam. Quando autorizado, jobs são persistidos e retentados no máximo conforme `max_retries`; erros salvam somente a classe de exceção. `meeting doctor` pode validar autenticação sem imprimir detalhes.

## Reunião interrompida

Os segmentos gravados no SQLite permanecem. Um próximo `meeting start` adquire lock de processo, marca a reunião anterior como `interrompida` e recria relatórios a partir do estado persistido.
