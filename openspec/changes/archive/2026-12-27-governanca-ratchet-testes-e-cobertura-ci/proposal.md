# Proposal

## Why

A auditoria estática do repositório `aresta_db` identificou dívida legada relevante na suíte de testes — **44 arquivos** ainda utilizam `unittest.mock` (`571 MagicMock`, `41 Mock`, `683 patch*`/`mocker.patch*`), **39 arquivos** usam `monkeypatch.setattr`/`delattr`/`setitem`/`delitem` como mocking disfarçado, **49 arquivos** invocam métodos privados (`._*`) nos testes, **28 blocos `except Exception` silenciosos** residem fora de `editor/` e o workflow `pr-code-validator.yml` executa `pytest` sem medição de cobertura (hoje em 94,71% de linha e 92,12% combinada linha+branch). Além disso, a execução da suíte expôs bugs concretos de isolamento Qt, vazamentos de conexões SQLite, empacotamento de `editor/caos/` com imports quebrados de `*_fake.py`, arquivos órfãos sem espelho `*_test.py` e lacunas em `build.py`.

Esta mudança inaugura a **Onda 0** de um plano em 5 ondas sequenciais: ela estanca novas violações imediatamente por meio de guardiões AST e de cobertura em modo *ratchet* (com teto zero para arquivos novos e auto-aperto obrigatório), além de corrigir os defeitos estruturais de infraestrutura encontrados na auditoria.

> **Governança PEA:** **Dispensa explícita de PEA** conforme Princípio XI do `AGENTS.md` e `openspec/config.yaml` — trata-se exclusivamente de governança de testes, cobertura no CI, correção de bugs internos de infraestrutura/isolamento e limpeza de arquivos mortos, sem introdução de funcionalidade de produto nem alteração de contratos em `aresta_api`.

## What Changes

- **Guardião AST de Governança de Testes com Ratchet (`tests/governanca_testes_test.py` + `tests/baseline_governanca_testes.json`)**:
  - **Proibição imediata (teto 0):** bloqueia qualquer importação de `*_fake.py` em código de produção (fora de `*_test.py`, `*_fake.py`, `tests/`, `conftest.py` e `editor/caos/`), bloqueia arquivos com prefixo legado `test_*.py`, exige espelhamento 1:1 (`.py` → `*_test.py` e `*_fake.py` → `*_fake_test.py`) em todo o repositório e bloqueia novos usos de `pytest-mock` (`mocker`).
  - **Ratchet auto-apertável por arquivo legado:** congela em `tests/baseline_governanca_testes.json` os tetos atuais (teto 0 para arquivos não listados) de ocorrências de `unittest.mock`/`patch`/`mocker`, `monkeypatch.setattr`/`delattr`/`setitem`/`delitem` (permitindo apenas `setenv`/`delenv`/`chdir`), chamadas a métodos privados `._*()` em testes (exceto `_set_*` em `editor/models/*_test.py`), `# pragma: no cover` e blocos `except` amplos silenciosos fora de `editor/`. Se um PR aumentar qualquer contagem ou deixar folga sem atualizar o baseline para baixo, o teste falha.
- **Validador de Cobertura no CI com Ratchet (`tests/validador_cobertura.py` + `tests/validador_cobertura_test.py` + `tests/baseline_cobertura.json` + `.coveragerc` + `.github/workflows/pr-code-validator.yml`)**:
  - Ativa `branch = True` e `exclude_lines` canônicos (`if __name__ == "__main__":`, `if TYPE_CHECKING:`, `raise NotImplementedError`, `...`) no `.coveragerc`.
  - Executa `pytest` com `--cov` e `--cov-branch` no `pr-code-validator.yml` e valida o relatório JSON via `tests/validador_cobertura.py`: exige **100% de cobertura de linha** para todo arquivo novo e para todos os ~202 arquivos já em 100%, e aplica ratchet por `missing_lines` e `missing_branches` (com auto-aperto obrigatório) para os arquivos legados abaixo de 100%, mantendo o contrato de saída `10` (`[VALIDACAO_PR]`) vs. `[ERRO_INTERNO_CI]`.
- **Correção de Bugs de Infraestrutura e Higiene (B1–B7)**:
  - **B1 (Isolamento Qt):** restaura `QApplication.setStyleSheet("")`, estilo e paleta padrão no teardown de `conftest.py`, e elimina o flakiness em `coleta_de_betas/curadoria/painel_curadoria_test.py` sob `-n 4`.
  - **B2 (Vazamento SQLite):** garante fechamento determinístico das conexões `sqlite3.Connection` em `serving/cliente_cloudflare_d1_fake.py` (`fechar()` + `weakref.finalize`), `scripts/gerar_catalogo_sqlite_lib_test.py` e `scripts/gerar_deltas_catalogo_test.py` (zerando os 9 `ResourceWarning`).
  - **B3 (Empacotamento de `editor/caos/`):** exclui `editor/caos/` do tarball em `editor/build.py` e do manifesto Flatpak em `editor/flatpak/com.arestaclimb.Editor.yaml`, garantindo isolamento total de `*_fake.py` fora do pacote de produção.
  - **B4 (Dependências `dev`):** remove a entrada duplicada `"moto"` em `pyproject.toml` e declara explicitamente `"responses"` enquanto não for removido na Onda 2 (evitando dependência fantasma transitiva).
  - **B5 (Arquivos mortos / espelhamento 1:1):** migra os 2 testes órfãos de `migracoes/append.py` para `migracoes/0002_centralizar_map_references_test.py` e remove os 6 arquivos mortos/órfãos (`migracoes/append.py`, `scripts/add_options.py`, `scripts/gerar_mapping_json.py`, `scripts/migrar_publicar_croqui.py`, `scripts/renomear_imagens.py`, `database/br_mg_ouro_preto_ouroboulder/limpar_imagens_ouroboulder.py`).
  - **B6 (`build.py` incompleto):** inclui `serving`, `geoespacial` e `coleta_de_betas` em `run_tests()` e `run_coverage()` de `build.py`.
  - **B7 (Warnings PySide6):** atualiza os construtores depreciados `QDragEnterEvent`/`QDragMoveEvent` para `QPointF` nos testes afetados.
  - **Remoção de `MagicMock` em `conftest.py`:** substitui `MagicMock()` de `ctypes.windll` por stub tipado simples em memória.

## Capabilities

### New Capabilities
- `governanca-testes-e-cobertura`: Guardião AST de conformidade da suíte de testes com os princípios do `AGENTS.md` (anti-mocking, anti-monkeypatch de atributos/módulos, isolamento de `*_fake.py`, espelhamento 1:1, chamadas privadas, `# pragma: no cover`, `except` silencioso) e validador de cobertura linha+branch em modo ratchet auto-apertável integrado ao CI de Pull Requests.

### Modified Capabilities
- `ci-cd-workflow-pr`: Extensão do workflow `pr-code-validator.yml` para coletar cobertura linha+branch e executar a verificação do ratchet de cobertura preservando o contrato `[VALIDACAO_PR]` (código `10`) vs. `[ERRO_INTERNO_CI]`.

## Impact

- **Workflows e CI:** `.github/workflows/pr-code-validator.yml`, `tests/workflow_pr_code_validator_test.py`.
- **Testes e Governança:** `conftest.py`, `.coveragerc`, `tests/governanca_testes.py`, `tests/governanca_testes_test.py`, `tests/baseline_governanca_testes.json`, `tests/validador_cobertura.py`, `tests/validador_cobertura_test.py`, `tests/baseline_cobertura.json`.
- **Empacotamento e Build:** `build.py`, `build_test.py`, `editor/build.py`, `editor/build_test.py`, `editor/flatpak/com.arestaclimb.Editor.yaml`, `tests/manifesto_flatpak_test.py`, `pyproject.toml`, `uv.lock`.
- **Correções pontuais:** `serving/cliente_cloudflare_d1_fake.py`, `serving/cliente_cloudflare_d1_fake_test.py`, `scripts/gerar_catalogo_sqlite_lib_test.py`, `scripts/gerar_deltas_catalogo_test.py`, `migracoes/0002_centralizar_map_references_test.py`, `editor/views/widget_editor_dados_test.py`, `editor/views/dialogos/dialogo_adicionar_mapa_test.py`, remoção dos 6 scripts mortos/órfãos.
