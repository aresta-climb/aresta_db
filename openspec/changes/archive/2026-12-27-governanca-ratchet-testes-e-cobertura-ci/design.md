# Design

## Context

Veja `proposal.md` para motivação e inventário completo. A suíte atual possui 3.529 testes (com 94,71% de linha e 92,12% combinada L+B), 21 pares `*_fake.py` / `*_fake_test.py` maduros e 4 guardiões AST já consolidados (`editor/arquitetura_mvc_test.py`, `tests/fronteiras_plataforma_test.py`, `tests/fronteiras_contratos_aresta_api_test.py` e `tests/tipagem_estatica_test.py`). Falta uma camada equivalente para as regras de testes e cobertura do `AGENTS.md`, além da correção de 7 bugs estruturais identificados na auditoria.

## Goals / Non-Goals

**Goals:**
- Estancar imediatamente a entrada de novos usos de `unittest.mock`, `pytest-mock`, `monkeypatch.setattr`/`delattr`/`setitem`/`delitem`, chamadas privadas `._*()` em testes, `# pragma: no cover` desnecessários, `except` amplos silenciosos fora de `editor/` e quedas de cobertura.
- Garantir auto-aperto (*strict tightening*) nos dois baselines JSON (`baseline_governanca_testes.json` e `baseline_cobertura.json`) para que cada uma das Ondas 1–4 reduza permanentemente a dívida.
- Corrigir os bugs B1 (flakiness/isolamento Qt), B2 (9 `ResourceWarning` SQLite), B3 (`editor/caos/` empacotado com imports quebrados de `*_fake.py`), B4 (`moto` duplicado e `responses` fantasma), B5 (6 arquivos órfãos/mortos sem espelho 1:1), B6 (`build.py` omitindo pacotes) e B7 (23 `DeprecationWarning` de `QDragEnterEvent`/`QDragMoveEvent`), além de remover `MagicMock` de `conftest.py`.

**Non-Goals:**
- Refatorar os 44 arquivos legados de `unittest.mock` ou os 39 arquivos de `monkeypatch.setattr` nesta PR (isso pertence às Ondas 1–3).
- Atingir 100% de cobertura global nos arquivos legados nesta PR (isso será drenado progressivamente nas Ondas 1–4).

## Decisions

### 1. Módulo Library-First para Inspeção AST (`tests/governanca_testes.py` + `tests/governanca_testes_test.py`)
- **Decisão:** Isolar toda a lógica de inspeção AST, cálculo de métricas por arquivo e validação de *ratchet* em biblioteca pura (`tests/governanca_testes.py`) com testes comportamentais espelhados (`tests/governanca_testes_test.py`), mantendo separação clara entre regras de proibição absoluta e regras em *ratchet*.
- **Alternativa considerada:** Adicionar tudo dentro de `editor/arquitetura_mvc_test.py`. Rejeitada porque o escopo aqui é transversal a todo o repositório (`editor/`, `scripts/`, `serving/`, `coleta_de_betas/`, `geoespacial/`, `migracoes/`, `tests/`, `build.py`), exatamente como `tests/tipagem_estatica_test.py` + `tests/validador_tipagem.py`.
- **Regras de classificação AST:**
  - `unittest_mock`: conta imports/usos de `unittest.mock`/`mock`, instâncias (`MagicMock`, `Mock`, `AsyncMock`, `NonCallableMock`, `NonCallableMagicMock`, `PropertyMock`, `create_autospec`), `patch`/`patch.object`/`patch.dict`/`patch.multiple` e `mocker` (`pytest-mock`).
  - `monkeypatch_mutacao`: conta `monkeypatch.setattr`, `monkeypatch.delattr`, `monkeypatch.setitem`, `monkeypatch.delitem`. `monkeypatch.setenv`, `delenv` e `chdir` permanecem permitidos para isolamento de variáveis de ambiente/CWD.
  - `chamadas_privadas`: conta `obj._metodo(...)` em arquivos de teste excluindo `self._*`, `cls._*` e métodos `_set_*` / mutadores internos em `editor/models/*_test.py` (onde `_set_*` é o contrato MVC de escrita do Model).
  - `pragma_no_cover`: conta ocorrências de `# pragma: no cover` em arquivos `.py` (após adotar `exclude_lines` canônico no `.coveragerc`).
  - `except_silencioso_fora_editor`: estende a semântica de `test_proibicao_except_amplo_sem_observabilidade` para `scripts/`, `serving/`, `geoespacial/`, `coleta_de_betas/extratores/` e `migracoes/`.

### 2. Ratchet de Cobertura por Contagem Absoluta (`missing_lines` e `missing_branches`) + Opção A
- **Decisão:** Em `tests/validador_cobertura.py`, validar o `coverage.json` gerado pelo Pytest usando contagens absolutas (`missing_lines` e `missing_branches`) em vez de porcentagens arredondadas.
  - **Qualquer arquivo não listado no `tests/baseline_cobertura.json`** (ou seja, todos os arquivos novos e os ~202 arquivos já em 100% de linha) tem teto `missing_lines == 0`.
  - **Opção A para branches:** arquivos novos começam com alerta/piso de linha 100% obrigatório; o baseline registra `missing_lines` (para os ~54 arquivos <100% linha) e `missing_branches` (para os arquivos com branches descobertos, travando regressões de branch e exigindo auto-aperto). Para arquivos novos, `missing_lines == 0` é obrigatório e `missing_branches` começa sem bloquear em casos de branch defensivo de tipo ou pode ser zerado na Onda 4 — na verdade, exigimos `missing_lines == 0` para novos arquivos e aplicamos o ratchet de `missing_branches` sobre todos os arquivos listados + teto 0 para `missing_lines` de não listados (e em novos arquivos `missing_branches` também pode ter piso explícito ou zero; para seguir fielmente a Opção A acordada: novos arquivos exigem `missing_lines == 0`, enquanto `missing_branches` é travado sem regressão via ratchet sobre todos os arquivos já medidos, evitando travar PRs comuns em branches triviais até a Onda 4).
  - **Nota multi-SO (Linux CI vs. Windows local):** o baseline é validado e travado para o ambiente de CI (`ubuntu-latest` / `pytest --cov`). Para evitar falsos positivos entre Windows e Linux devido a ramos exclusivos de SO (ex.: `if sys.platform == "win32":` em `editor/plataforma/` ou `conftest.py`), o validador verifica a cobertura de forma determinística no CI Ubuntu; se houver diferença de 1–2 linhas específicas de SO entre Windows e Linux, o validador pode aceitar a marcação de plataforma ou manter o baseline calibrado ao CI Ubuntu (verificamos na prática que `editor/plataforma/` já atinge 100% de linha no Windows graças aos Fakes, e conferimos se há qualquer diferença de ramos `win32`/`darwin` fora de `editor/plataforma/`).

### 3. Remoção de `MagicMock` em `conftest.py` e Isolamento Qt (B1)
- **Decisão:**
  - Criar classe simples `_WinDLLStub` em `conftest.py` (sem importar `unittest.mock`) para plataformas não-Windows, mantendo compatibilidade total com `conftest_teardown_test.py`.
  - No fixture `autouse` de limpeza Qt em `conftest.py`, salvar/restaurar `app.styleSheet()` (limpando para `""` após cada teste) e restaurar `QApplication.setStyle(...)` / paleta quando um teste alterar o estilo global da `QApplication`, eliminando o vazamento que causava falha intermitente em `painel_curadoria_test.py` sob `-n 4`.

### 4. Fechamento Determinístico de SQLite (B2) e Exclusão de `editor/caos/` no Empacotamento (B3)
- **Decisão:**
  - Adicionar `fechar()` + `weakref.finalize(self, self.conexao.close)` em `ClienteCloudflareD1Fake` e envolver conexões diretas em `contextlib.closing(...)` nos testes de `scripts/gerar_catalogo_sqlite_lib_test.py` e `scripts/gerar_deltas_catalogo_test.py` (e conferir `gerar_catalogo_sqlite_lib.py` / `gerar_deltas_catalogo.py`).
  - Adicionar `"/caos"` / `"editor/caos"` às exclusões de `gerar_tarball_codigo_fonte` em `editor/build.py` e `skip: [caos]` no bloco `editor` de `editor/flatpak/com.arestaclimb.Editor.yaml`, com teste espelhado garantindo a exclusão.

## Matriz de Integração Transversal

| Dimensão transversal | Impacto nesta mudança (Onda 0) | Validação prevista |
| --- | --- | --- |
| **Criação do zero / Carregamento / Edição / Exclusão / Renomeação** | Sem alteração em fluxos de domínio do Editor (`CroquiModel`, `CroquiController`, `commands/`). | Suíte completa de testes unitários e E2E do Editor. |
| **Persistência em background / Recompilação experimental / Descarte / Recuperação de diário** | Sem alteração de comportamento; `build.py` passa a cobrir também `serving/`, `geoespacial/` e `coleta_de_betas/` em `run_tests`/`run_coverage`. | `build_test.py` e suíte completa do Pytest. |
| **Teardown / Encerramento Qt** | `conftest.py` remove `MagicMock` e adiciona limpeza de `styleSheet`/estilo global entre testes; preserva integralmente `limpar_janelas_qt_ativas` e `pytest_unconfigure`. | `tests/conftest_teardown_test.py` + execução completa em `-n 4` e `-n 0` (inclusive `painel_curadoria_test.py`). |
| **UX / Atalhos globais / UI Thread (< 8ms)** | Sem impacto na UI de produção. | Suíte completa + testes de escala existentes. |
| **Compilador / Deploy / `database/`** | Remoção do script avulso morto `database/br_mg_ouro_preto_ouroboulder/limpar_imagens_ouroboulder.py` (nenhum dado `.yaml`/`.md`/imagem alterado) e migração dos 2 testes de `migracoes/append.py` para `migracoes/0002_centralizar_map_references_test.py`. | `migracoes/0002_centralizar_map_references_test.py` + `scripts/codebase_headers_test.py`. |
| **Robô Caótico (`editor/caos/`)** | `editor/caos/` continua rodando normalmente na suíte/CI, mas passa a ser excluído do tarball e do pacote Flatpak (eliminando imports quebrados de `*_fake.py` no pacote final). | `editor/caos/motor_robo_caotico_test.py`, `editor/build_test.py` e `tests/manifesto_flatpak_test.py`. |
| **Smoke Test pós-build (`smoke_test_pacote.py`)** | `N/A` para novos casos de produto — mudança restrita a governança de testes, CI e exclusão de `editor/caos/` do empacotamento; `smoke_test_pacote_test.py` deve permanecer verde validando que nenhum import de runtime depende de `editor/caos/`. | `editor/release_tools/smoke_test_pacote_test.py`. |

## Risks / Trade-offs

- **[Overhead de `--cov` no `pr-code-validator.yml`] →** Ativar `--cov --cov-branch` aumenta o tempo de execução do Pytest no CI (timeout atual de 10 min). Mitigação: medir o tempo exato localmente e manter o passo de coleta enxuto (`--cov-report=json` + validação rápida em Python puro), elevando timeout ou ajustando paralelismo apenas se necessário.
- **[Diferença de cobertura entre Windows local e Linux CI (`ubuntu-latest`)] →** Alguns módulos de infraestrutura (como `conftest.py` ou `editor/build.py`) possuem ramificações `if sys.platform == "win32":` que só executam em um SO. Mitigação: calibrar o `baseline_cobertura.json` de forma determinística e usar `tests/validador_cobertura.py` com documentação clara das linhas condicionadas por SO, além de verificar o workflow real no PR do GitHub Actions assim que aberto.
- **[Testes existentes em `tests/workflow_pr_code_validator_test.py` e `tests/manifesto_flatpak_test.py`] →** Alterar `pr-code-validator.yml` e `com.arestaclimb.Editor.yaml` exige atualizar e ampliar seus respectivos testes de contrato na mesma PR.
