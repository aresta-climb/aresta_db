# Tasks

## 1. Filtro de Subconjunto nas Ações em Lote do CroquiController

- [x] 1.1 Escrever teste comportamental em `editor/controllers/croqui_controller_test.py` validando `aprovar_betas_nao_revisados_por_score` e `rejeitar_betas_nao_revisados_por_score` com `alvos_filtrados` (incluindo reversão atômica via `undo()`/`redo()`) e confirmar falha inicial (Red) via `uv run pytest editor/controllers/croqui_controller_test.py -k "alvos_filtrados"`
- [x] 1.2 Implementar o parâmetro opcional `alvos_filtrados: set[tuple[str, int]] | None = None` em `CroquiController.aprovar_betas_nao_revisados_por_score` e `rejeitar_betas_nao_revisados_por_score` em `editor/controllers/croqui_controller.py`, verificando aprovação e 100% de cobertura das linhas alteradas com `uv run pytest editor/controllers/croqui_controller_test.py -k "por_score or alvos_filtrados"`

## 2. Paginação por Seção e Barra de Busca Textual no PainelCuradoria

- [x] 2.1 Escrever testes comportamentais em `coleta_de_betas/curadoria/painel_curadoria_test.py` cobrindo: paginação das 4 seções (`TAMANHO_PAGINA_CURADORIA = 50`, ocultação quando `<= tamanho_pagina`, navegação `◀ Anterior` / `Próxima ▶` e recuo automático ao esvaziar a última página), busca textual insensível a acentos/caixa com contagem `(<filtrados> de <total>)`, ações em lote respeitando filtro textual + múltiplas páginas, e benchmark/geometria com `9.019` betas rejeitados garantindo ausência de sobreposição entre cards (`y1 >= y0 + 112`) e expansão `< 8 ms`, confirmando falha inicial (Red)
- [x] 2.2 Implementar `normalizar_texto_busca`, `BarraPaginacaoSecao`, `campo_busca` na barra superior, coleta O(página) de especificações e limpeza `O(1)` reversa em `coleta_de_betas/curadoria/painel_curadoria.py`, verificando 100% de cobertura comportamental via `uv run pytest coleta_de_betas/curadoria/painel_curadoria_test.py --cov=coleta_de_betas.curadoria.painel_curadoria --cov-report=term-missing`

## 3. Verificação Integrada de Qualidade e Tipagem

- [x] 3.1 Executar suíte de testes de curadoria, controlador e área principal juntamente com verificação de lint/formatação (`ruff`) e tipagem estática nos arquivos tocados, garantindo zero regressões e 100% de cobertura comportamental

## Workflow follow-up

- Sincronizar `specs/curation-panel/spec.md` com `openspec/specs/curation-panel/spec.md` e arquivar a mudança `paginar-e-filtrar-painel-curadoria-betas`.
- Realizar commit atômico apenas das alterações desta mudança (com DCO `Signed-off-by`) e `git push`.
