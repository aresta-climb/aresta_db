# Tasks

## 1. Utilitários, Core de Imagem/Storage, Main, MCP, Migrações, Scripts, Serving e Teardown

- [x] 1.1 Eliminar 100% de `unittest.mock` e `monkeypatch.setattr`/`delattr`/`setitem`/`delitem` em `editor/core/processamento_imagem_campo_test.py`, `editor/core/storage_test.py`, `editor/core/transformacoes_imagem_test.py`, `editor/main_test.py`, `editor/mcp/servidor_test.py`, `migracoes/0005_migrar_uids_e_rotulos_test.py`, `scripts/gerar_placas_qrcodes_lib_test.py`, `scripts/migrador_test.py`, `serving/integrador_pr_lib_test.py` e `tests/conftest_teardown_test.py`.

## 2. Workers e Controlador de Publicação

- [x] 2.1 Eliminar 100% de `unittest.mock` em `editor/core/worker_test.py` e `editor/controllers/publish_controller_test.py` usando instâncias reais (`ExperimentalWorkspace`, `LocalRepoWorkspace`, `GerenciadorHistorico`, `tmp_path`) e Fakes determinísticos (`ServicoSubmissaoFake`, `GerenciadorSessaoFake`, `AdaptadorPlataformaFake`, `ProvedorDialogosSistemaFake`), sem regressão de cobertura em `worker.py` e `publish_controller.py`.

## 3. Janela Principal e Imagens (`editor/legacy_views/`)

- [x] 3.1 Eliminar 100% de `unittest.mock` e `monkeypatch.setattr` em `area_principal_test.py`, `area_principal_historico_test.py`, `area_principal_conexao_test.py`, `area_principal_imagens_integracao_test.py`, `mapas_imagens_integracao_test.py` e `widget_editor_imagens_substituicao_test.py`, sem regressão de cobertura em `area_principal.py` e `widget_editor_imagens.py`.

## 4. Editor de Dados e Campo de Imagem (`editor/views/`)

- [x] 4.1 Eliminar 100% de `unittest.mock` e `monkeypatch.setattr` em `widget_editor_dados_test.py`, `widget_editor_dados_mapas_test.py` e `widget_campo_imagem_test.py`, sem regressão de cobertura em `widget_editor_dados.py` e `widget_campo_imagem.py`.

## 5. Editor de Mapas e Rotas (`editor/views/`)

- [x] 5.1 Eliminar 100% de `unittest.mock`/`mocker` e `monkeypatch.setattr` em `widget_editor_mapas_test.py`, `widget_editor_mapas_imagem_test.py` e `dialogo_nova_rota_mapa_test.py`, sem regressão de cobertura em `widget_editor_mapas.py` e `dialogo_nova_rota_mapa.py`.

## 6. Remoção de `pytest-mock`, Proibição Absoluta AST e Validação Integrada

- [x] 6.1 Remover `"pytest-mock"` de `pyproject.toml` e `uv.lock`, promover `unittest_mock` e `monkeypatch_mutacao` para proibição absoluta (zero-tolerância) em `tests/governanca_testes.py` (+ `tests/governanca_testes_test.py`), apertar `tests/baseline_governanca_testes.json` e `tests/baseline_cobertura.json`, e validar `ruff`, `mypy`, governança AST e suítes alteradas.

## Workflow follow-up

- Sincronizar delta spec `governanca-testes-e-cobertura`, arquivar `refatorar-testes-comportamentais-ui-e-workers`, commitar com DCO (`git commit -s`), enviar branch `refactor/onda-3-refatorar-monolitos-ui-workers` e abrir PR 4 empilhada sobre a Onda 2.
