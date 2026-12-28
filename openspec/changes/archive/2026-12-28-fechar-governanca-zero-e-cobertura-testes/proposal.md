# Proposal

## Why

Após as Ondas 0–3, o repositório `aresta_db` atingiu **zero ocorrências** de `unittest.mock`/`pytest-mock` e **zero ocorrências** de `monkeypatch` de mutação (`setattr`/`delattr`/`setitem`/`delitem`). Contudo, ainda restam em `tests/baseline_governanca_testes.json` 63 arquivos com dívida legada de:
- **347 chamadas diretas a métodos privados (`._*`)** em 35 arquivos de teste (Princípio III — proibição de *change-detector tests*);
- **35 marcadores `# pragma: no cover`** em 20 arquivos (4 deles falsos positivos de literais de string no próprio guardião AST);
- **23 blocos `except` amplos silenciosos** em 12 arquivos fora de `editor/` (Princípio VIII — Fail-Fast e observabilidade).

Além disso, em `tests/baseline_cobertura.json`, vários módulos pequenos/médios (incluindo `editor/plataforma/windows/*` no CI Linux, workers `QThread` em `painel_agente_ia.py`/`tela_de_abertura.py`/`gerenciador_agente_ia.py`, `coleta_de_betas/`, `serving/`, `migracoes/`, `editor/release_tools/bump_version.py` e `scripts/`) ainda possuem lacunas fáceis de eliminar por design e testes comportamentais reais.

Esta **Onda 4** conclui o plano de 5 ondas zerando **100% da dívida de governança AST** (excluindo definitivamente `tests/baseline_governanca_testes.json`) e elevando substancialmente a cobertura linha+branch cross-platform com aperto rigoroso de `tests/baseline_cobertura.json`.

> **Governança PEA:** **Dispensa explícita de PEA** conforme Princípio XI do `AGENTS.md` — refatoração interna de suíte de testes, observabilidade de exceções e cobertura comportamental, sem alteração de funcionalidades de produto nem contratos de `aresta_api`.

## What Changes

- **Eliminação total de `except` silenciosos fora de `editor/` (23 → 0)** e **`# pragma: no cover` (35 → 0):**
  - Detecção de `# pragma: no cover` via `tokenize.COMMENT` em `tests/governanca_testes.py` (eliminando falsos positivos em strings literais).
  - Substituição dos 23 blocos `except` silenciosos em `coleta_de_betas/`, `geoespacial/`, `migracoes/` e `scripts/` por logging explícito (`logging.warning`/`error`) ou propagação fail-fast.
  - Remoção de todos os 31 `# pragma: no cover` reais cobrindo os ramos por comportamento ou simplificando código morto/inalcançável (Princípio IV).
- **Eliminação total de chamadas privadas `._*()` em testes (347 → 0 nos 35 arquivos):**
  - Refatoração dos testes para exercer exclusivamente APIs públicas, sinais Qt e interações reais, promovendo ou simplificando helpers quando apropriado.
- **Exclusão definitiva de `tests/baseline_governanca_testes.json` e Tolerância Zero Absoluta na Governança AST:**
  - `tests/governanca_testes.py` e `tests/governanca_testes_test.py` passam a impor **teto zero absoluto** para todas as 5 métricas (`unittest_mock`, `monkeypatch_mutacao`, `chamadas_privadas`, `pragma_no_cover`, `except_silencioso_fora_editor`), sem arquivo de baseline legado.
- **Fechamento cross-platform de lacunas de cobertura linha+branch:**
  - Injeção de fronteira Windows em `editor/plataforma/windows/integracao.py` e `servico_loja.py` para atingir 100% de linha tanto em Windows quanto em Ubuntu CI.
  - Propagação de tracer (`sys.settrace(sys.gettrace() or threading.gettrace())` + método filho) em `QThread.run()` de `painel_agente_ia.py`, `tela_de_abertura.py`, `gerenciador_agente_ia.py` e `tela_de_carregamento.py`.
  - Cobertura comportamental integral em módulos não-monolíticos (`coleta_de_betas/`, `serving/`, `migracoes/`, `editor/controllers/`, `editor/caos/`, `editor/release_tools/`, `scripts/` auxiliares) com aperto obrigatório em `tests/baseline_cobertura.json`.

## Capabilities

### New Capabilities
*(nenhuma)*

### Modified Capabilities
- `governanca-testes-e-cobertura`: Substitui o ratchet legado de governança AST por **tolerância zero absoluta** em todas as 5 métricas (excluindo `tests/baseline_governanca_testes.json`), mantendo o ratchet auto-apertável de cobertura (`tests/baseline_cobertura.json`) apenas para os monolitos legados residuais.

## Impact

- **Governança AST:** `tests/governanca_testes.py`, `tests/governanca_testes_test.py`, remoção de `tests/baseline_governanca_testes.json`.
- **Observabilidade e `# pragma: no cover`:** `coleta_de_betas/`, `geoespacial/`, `migracoes/`, `scripts/`, `serving/`, `editor/build.py`, `editor/ia/catalogo_acp.py`, `editor/main.py`, `editor/mcp/sessao_headless.py`, `editor/release_tools/smoke_test_pacote.py`, `editor/views/canvas_geografico_navegacao.py`, `editor/views/widget_editor_navegacao.py`.
- **Testes sem chamadas privadas e cobertura expandida:** 35 arquivos de teste sem `._*()`, módulos `editor/plataforma/windows/*`, `QThread` workers e pacotes auxiliares + aperto de `tests/baseline_cobertura.json`.
