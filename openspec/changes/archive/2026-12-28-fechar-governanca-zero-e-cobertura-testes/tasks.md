# Tasks

## 1. Zerar `except` Silenciosos Fora de `editor/` e `# pragma: no cover`

- [x] 1.1 Corrigir detecção de `# pragma: no cover` via `tokenize.COMMENT` em `tests/governanca_testes.py`, eliminar os 23 `except` silenciosos fora de `editor/` (12 arquivos) e remover todos os 31 `# pragma: no cover` reais em produção e testes, garantindo zero regressão de cobertura.

## 2. Zerar Chamadas Privadas (`._*()`) em Todos os 35 Arquivos de Teste

- [x] 2.1 Eliminar 100% das chamadas privadas (140 ocorrências em 17 arquivos) em `coleta_de_betas/`, `editor/caos/`, `editor/commands/`, `editor/core/`, `editor/legacy_views/`, `editor/main_test.py`, `editor/mcp/servidor_test.py`, `scripts/deploy_generated_test.py` e `tests/`, sem regressão de cobertura.
- [x] 2.2 Eliminar 100% das chamadas privadas (106 ocorrências em 17 arquivos) em `editor/views/` (exceto `widget_editor_dados_test.py`), sem regressão de cobertura.
- [x] 2.3 Eliminar 100% das chamadas privadas (101 ocorrências) em `editor/views/widget_editor_dados_test.py`, sem regressão de cobertura em `widget_editor_dados.py`.

## 3. Fechamento Cross-Platform de Cobertura (`QThread`, Windows, Pacotes Auxiliares)

- [x] 3.1 Fechar lacunas de cobertura em `editor/plataforma/windows/*` (cross-platform Windows + Ubuntu), `QThread` workers (`painel_agente_ia.py`, `tela_de_abertura.py`, `gerenciador_agente_ia.py`, `tela_de_carregamento.py`), `editor/core/atualizador_ui.py`, `editor/core/servidor_oauth_callback.py`, `editor/controllers/croqui_controller.py` e `editor/caos/*`.
- [x] 3.2 Fechar lacunas de cobertura em `coleta_de_betas/`, `serving/`, `migracoes/`, `editor/release_tools/bump_version.py` e módulos auxiliares de `scripts/` (`validador_cabecalhos.py`, `visualizar_uso_protobuf_lib.py`, `visualizar_uso_protobuf.py`, `editar_imagens.py`, `gerenciar_uids_lib.py`, `exportar_para_anchor_ledge.py`, `comprimir_imagens.py`).

## 4. Remoção de `tests/baseline_governanca_testes.json`, Tolerância Zero AST e Validação Final

- [x] 4.1 Excluir `tests/baseline_governanca_testes.json`, atualizar `tests/governanca_testes.py` e `tests/governanca_testes_test.py` para tolerância zero absoluta em todas as 5 métricas, apertar `tests/baseline_cobertura.json` para o mínimo residual e validar `ruff`, `mypy --strict`, guardiões AST e suíte completa de testes.

## Workflow follow-up

- Sincronizar delta spec `governanca-testes-e-cobertura`, arquivar `fechar-governanca-zero-e-cobertura-testes`, commitar com DCO (`git commit -s`), enviar branch `refactor/onda-4-cobertura-integral-proibicao-mocks` e abrir PR 5 empilhada sobre a Onda 3.
