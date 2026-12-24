# Tarefas — Licenciamento Camada Comunitária Aberta e Corte Limpo (PEA-0037)

- [x] 1. Escrever testes de contrato (TDD Red) em `tests/contrato_licenciamento_dinamico_test.py` (1 comportamento por teste, cabeçalho SPDX `MPL-2.0`, incluindo verificação via `git ls-files` de ausência de `interacoes/` e `docs/arquitetura_contas_cadenas_comunidade.pdf`).
- [x] 2. Remover em corte limpo o documento obsoleto `docs/arquitetura_contas_cadenas_comunidade.pdf` (`git rm`).
- [x] 3. Atualizar `LICENCAS_RESUMO.md` (ajuste introdutório da seção 3, subseção 3.3 da camada comunitária ODbL 1.0 com link oficial, atribuição, sem Git offload e nota de remoção; subseção 3.4 delimitando `previsao.*` e `indice.*` fora da ODbL 1.0 com as 7 fontes meteorológicas e link `LICENCA.txt`).
- [x] 4. Atualizar `README.md` na seção de licenciamento espelhando `LICENCAS_RESUMO.md` (incluindo exclusão das camadas meteorológicas da ODbL 1.0, link ODbL 1.0 e `https://dinamico.arestaclimb.com/LICENCA.txt`).
- [x] 5. Executar `uv run ruff check` e `uv run pytest tests/contrato_licenciamento_dinamico_test.py` (+ suíte completa afetada) validando 100% verde.
