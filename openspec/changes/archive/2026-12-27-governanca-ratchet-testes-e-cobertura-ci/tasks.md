# Tasks

## 1. Higiene Estrutural, Isolamento Qt/SQLite e Empacotamento (Bugs B1–B7)

- [x] 1.1 Remover `unittest.mock.MagicMock` de `conftest.py` (substituindo por stub tipado simples `_WinDLLStub` fora do Windows) e adicionar isolamento de `styleSheet`/estilo/paleta global da `QApplication` no teardown entre testes, validando que `tests/conftest_teardown_test.py` e `coleta_de_betas/curadoria/painel_curadoria_test.py` passam tanto isolados quanto em paralelo (`-n 4`).
- [x] 1.2 Corrigir vazamentos de conexões `sqlite3.Connection` (B2) adicionando `fechar()` + `weakref.finalize` em `serving/cliente_cloudflare_d1_fake.py` (com teste espelhado em `serving/cliente_cloudflare_d1_fake_test.py`) e fechando conexões em `scripts/gerar_catalogo_sqlite_lib_test.py`, `scripts/gerar_deltas_catalogo_test.py`, `scripts/gerar_catalogo_sqlite_lib.py` e `scripts/gerar_deltas_catalogo.py`, verificando 0 `ResourceWarning: unclosed database` ao executar esses testes com `-W default`.
- [x] 1.3 Excluir `editor/caos/` do empacotamento em `editor/build.py` (`gerar_tarball_codigo_fonte`) e `editor/flatpak/com.arestaclimb.Editor.yaml` (B3), atualizando `editor/build_test.py` e `tests/manifesto_flatpak_test.py` para garantir ausência de `editor/caos/` e `*_fake.py` no pacote final.
- [x] 1.4 Migrar os 2 testes de `migracoes/append.py` para `migracoes/0002_centralizar_map_references_test.py`, remover os 6 arquivos mortos/órfãos (`migracoes/append.py`, `scripts/add_options.py`, `scripts/gerar_mapping_json.py`, `scripts/migrar_publicar_croqui.py`, `scripts/renomear_imagens.py`, `database/br_mg_ouro_preto_ouroboulder/limpar_imagens_ouroboulder.py`) (B5), incluir `serving`, `geoespacial` e `coleta_de_betas` em `build.py` + `build_test.py` (B6), limpar duplicata `"moto"` / declarar `"responses"` em `pyproject.toml` + `uv.lock` (B4) e atualizar `QDragEnterEvent`/`QDragMoveEvent` para `QPointF` em `editor/views/widget_editor_dados_test.py` e `editor/views/dialogos/dialogo_adicionar_mapa_test.py` (B7), verificando 0 `DeprecationWarning` nesses testes.

## 2. Guardião AST de Governança de Testes com Ratchet Auto-Apertável

- [x] 2.1 Implementar em TDD a biblioteca `tests/governanca_testes.py` e sua suíte espelhada `tests/governanca_testes_test.py` cobrindo: (a) proibições absolutas (`*_fake.py` em produção, espelhamento 1:1 `.py` → `*_test.py`, ausência de prefixo `test_*.py`), (b) métricas AST por arquivo (`unittest_mock`, `monkeypatch_mutacao`, `chamadas_privadas`, `pragma_no_cover`, `except_silencioso_fora_editor`) e (c) validação de *ratchet* com teto 0 para novos arquivos e auto-aperto obrigatório.
- [x] 2.2 Gerar `tests/baseline_governanca_testes.json` congelando o estado exato pós-Grupo 1 e validar que `uv run pytest tests/governanca_testes_test.py` passa integralmente em tempo de execução rápido.

## 3. Validador de Cobertura Linha+Branch no CI com Ratchet

- [x] 3.1 Atualizar `.coveragerc` com `branch = True` e `exclude_lines` canônicos (`if __name__ == "__main__":`, `if TYPE_CHECKING:`, `raise NotImplementedError`, `...`), implementar em TDD `tests/validador_cobertura.py` + `tests/validador_cobertura_test.py` (100% de cobertura de linha obrigatória para arquivos novos e não listados, ratchet auto-apertável de `missing_lines` e `missing_branches` para legados, exit code `10` em violação e `2` em erro de arquivo/JSON).
- [x] 3.2 Medir a cobertura completa real da suíte após os ajustes anteriores, gerar `tests/baseline_cobertura.json`, integrar `--cov` + validação do ratchet em `.github/workflows/pr-code-validator.yml` com etapas sentinela `[VALIDACAO_PR]` / `[ERRO_INTERNO_CI]` e atualizar `tests/workflow_pr_code_validator_test.py` para cobrir o novo contrato.

## 4. Verificação Integrada Final (Onda 0)

- [x] 4.1 Executar `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest tests/tipagem_estatica_test.py tests/governanca_testes_test.py tests/validador_cobertura_test.py tests/workflow_pr_code_validator_test.py` e a suíte completa com `--cov --cov-branch` + validação de `tests/validador_cobertura.py`, confirmando 0 falhas, 0 violações de tipagem/lint e 0 regressões (inclusive em `editor/release_tools/smoke_test_pacote_test.py` e `editor/caos/motor_robo_caotico_test.py`).

## Workflow follow-up

- Sincronizar delta specs para `openspec/specs/` e arquivar `governanca-ratchet-testes-e-cobertura-ci`.
- Commitar com DCO (`git commit -s`), enviar branch `refactor/onda-0-governanca-ratchet-testes` e abrir PR contra `main`.
