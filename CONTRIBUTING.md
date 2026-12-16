# Contribuição

- Leia `AGENTS.md`, `SECURITY.md` e `PRIVACY.md` antes de modificar captura ou integração externa.
- Preserve limites modulares entre captura, ASR, armazenamento, relatórios e análise.
- Nunca adicione transcrições, áudio, bancos, modelos, tokens ou `.env` ao Git.
- Use apenas fixtures sintéticas ou materiais autorizados nos testes; nunca inicie captura real durante testes automatizados.
- Execute `python -m unittest discover -s tests -v`, `python -m compileall src tests` e revise `git diff --check`.
- Atualize `CHANGELOG.md` e faça commits locais pequenos e descritivos. Não publique remotes sem pedido explícito.
- Documente resultados observados; não apresente inferência sintética como homologação de produção.
