# Proposal: Refatorar Testes Comportamentais de UI, Workers e Utilitários (Onda 3)

> **Governança PEA:** **Dispensa PEA** — refatoração técnica interna da suíte de testes e injeção opcional de fronteiras sem mudança de funcionalidade de produto nem de contratos em `aresta_api`.

## Why

Após as Ondas 0, 1 e 2, a dívida legada de `unittest.mock`/`pytest-mock` e `monkeypatch` de mutação (`setattr`/`delattr`/`setitem`/`delitem`) caiu de 1.449 mocks / 188 monkeypatches para 699 mocks e 113 monkeypatches concentrados nos 24 arquivos restantes (principalmente os monolitos de UI/workers: `widget_editor_mapas_test.py`, `area_principal_test.py`, `worker_test.py`, `publish_controller_test.py`, `widget_editor_dados_test.py`, `conftest_teardown_test.py` e utilitários leves).

Enquanto esses 24 arquivos permanecerem no baseline de governança, o repositório ainda precisa carregar a dependência `pytest-mock` e manter tolerância legada para mocks e mutações de atributos no guardião AST. Eliminar integralmente todos os 699 usos de `unittest.mock`/`mocker` e 113 usos de `monkeypatch` de mutação permite promover a proibição absoluta imediata (zero-tolerância) dessas duas práticas em todo o repositório e remover `pytest-mock` de `pyproject.toml` e `uv.lock`.

## What Changes

1. **Utilitários, Core de Imagem/Storage, Main, MCP, Migrações, Scripts, Serving e Teardown:**
   - Eliminar 100% de `unittest.mock` e `monkeypatch.setattr`/`delattr`/`setitem`/`delitem` em `processamento_imagem_campo_test.py`, `storage_test.py`, `transformacoes_imagem_test.py`, `main_test.py`, `mcp/servidor_test.py`, `migracoes/0005_migrar_uids_e_rotulos_test.py`, `scripts/gerar_placas_qrcodes_lib_test.py`, `scripts/migrador_test.py`, `serving/integrador_pr_lib_test.py` e `tests/conftest_teardown_test.py`.
2. **Workers e Controlador de Publicação:**
   - Eliminar 100% de `unittest.mock` em `editor/core/worker_test.py` e `editor/controllers/publish_controller_test.py` usando workspaces reais em `tmp_path`, `ServicoSubmissaoFake`, `GerenciadorSessaoFake`, `AdaptadorPlataformaFake` e `usar_dialogos_sistema_fake()`, reduzindo também acoplamento a métodos privados e `unittest.TestCase`.
3. **Janela Principal e Imagens (`editor/legacy_views/`):**
   - Eliminar 100% de `unittest.mock` e `monkeypatch.setattr` em `area_principal_test.py`, `area_principal_historico_test.py`, `area_principal_conexao_test.py`, `area_principal_imagens_integracao_test.py`, `mapas_imagens_integracao_test.py` e `widget_editor_imagens_substituicao_test.py`, elevando a cobertura de `widget_editor_imagens.py` quando aplicável.
4. **Editor de Dados e Campo de Imagem (`editor/views/`):**
   - Eliminar 100% de `unittest.mock` e `monkeypatch.setattr` em `widget_editor_dados_test.py`, `widget_editor_dados_mapas_test.py` e `widget_campo_imagem_test.py`, mantendo ou elevando cobertura de `widget_editor_dados.py` e `widget_campo_imagem.py`.
5. **Editor de Mapas e Rotas (`editor/views/`):**
   - Eliminar 100% de `unittest.mock`/`mocker` e `monkeypatch.setattr` em `widget_editor_mapas_test.py`, `widget_editor_mapas_imagem_test.py` e `dialogo_nova_rota_mapa_test.py`, mantendo ou elevando cobertura de `widget_editor_mapas.py`.
6. **Remoção de `pytest-mock` e Proibição Absoluta AST:**
   - Remover `"pytest-mock"` de `pyproject.toml` e `uv.lock`.
   - Atualizar `tests/governanca_testes.py` para proibir absolutamente (`0` tolerância, sem baseline) `unittest.mock`, `pytest-mock` (`mocker`) e `monkeypatch.setattr`/`delattr`/`setitem`/`delitem`, e apertar `tests/baseline_governanca_testes.json` e `tests/baseline_cobertura.json`.

## Capabilities

### Modified Capabilities
- `governanca-testes-e-cobertura`: promove a proibição de `unittest.mock`, `pytest-mock` e `monkeypatch` de mutação (`setattr`/`delattr`/`setitem`/`delitem`) de modo ratchet para proibição absoluta com tolerância zero em todo o repositório.

## Impact

- **Testes:** 24 arquivos de teste refatorados para testes comportamentais com instâncias reais, `tmp_path` e Fakes determinísticos.
- **Produção:** apenas injeções opcionais keyword-only retrocompatíveis (ou limpeza de caminhos mortos/bugs reais encontrados durante a migração), sem mudança de UX ou contrato externo.
- **Dependências:** remoção de `"pytest-mock"` do grupo `dev` em `pyproject.toml` e `uv.lock`.
- **Governança CI:** `unittest_mock == 0` e `monkeypatch_mutacao == 0` passam a ser invariantes absolutos bloqueantes no Pytest.
