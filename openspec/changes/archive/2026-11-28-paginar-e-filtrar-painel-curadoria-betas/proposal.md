# Proposal

## Why

Croquis de médio e grande porte (como Gruta do Baú com 338 vias e `9.019` itens em `betas_rejeitados`, ou Pedra Grande com `9.616` itens) estouram o teto físico `QLAYOUTSIZE_MAX = 524.287 px` do motor de layout `QVBoxLayout` do Qt6 ao expandir seções acima de `~4.369` cards (`120 px` por card), fazendo os `CardBetaCuradoria` (`setFixedHeight(112)`) se sobreporem a cada `59 px` e travando a thread principal por mais de `10 s` devido à instanciação de dezenas de milhares de `QWidget`s, `QLayout`s, recálculo quadrático de layout/QSS e limpeza `O(N²)` via `takeAt(0)`.

## What Changes

- **Barra de busca textual única no topo do `PainelCuradoria`**: adiciona um `QLineEdit` com botão de limpeza rápida (`✕`) na barra superior ao lado do combo de escalada, filtrando simultaneamente as 4 seções (insensível a maiúsculas/minúsculas e acentos) por título, URL, nome da escalada, nome do setor, justificativa da LLM ou snippets, resetando as seções para a página 1 e exibindo `(filtrados de total)` nos cabeçalhos quando houver busca ativa.
- **Paginação por seção (`TAMANHO_PAGINA_CURADORIA = 50`)**: limita cada uma das 4 seções Expando a instanciar e reconciliar no máximo 1 página de `CardBetaCuradoria` por vez (`<= 50` cards = `~6.000 px << 524.287 px`), ocultando os controles de paginação quando a seção tiver `<= 50` itens filtrados e exibindo barra compacta (`◀ Anterior`, `Mostrando X–Y de N (Página P de T)`, `Próxima ▶`) quando exceder o limite.
- **Coleta leve O(página) e limpeza O(1) por item**: substitui a criação antecipada de milhares de dicionários e `functools.partial` em `atualizar_visualizacao()` / `_renderizar_cards_rejeitados()` por descritores leves em memória, construindo especificações de cards exclusivamente para a fatia da página visível (e apenas quando a seção `4. Betas Rejeitados` estiver expandida) e removendo itens de layout de trás para frente (`takeAt(count - 1)`), mantendo o orçamento `< 8 ms` na thread principal (Princípio IX).
- **Ações em lote da seção `2. Betas Não Revisados` coerentes com o filtro ativo**: garante que os contadores e cliques em `✅ Aprovar >= X%` e `❌ Rejeitar < X%` operem exatamente sobre o subconjunto filtrado da seção `2. Betas Não Revisados` (todas as páginas que atendem ao combo de escalada + filtro textual ativo) em um único grupo de Undo/Redo (`CmdMacro`).

## Capabilities

### New Capabilities
<!-- Nenhuma nova capability isolada; estende curation-panel existente. -->

### Modified Capabilities
- `curation-panel`: adiciona os requisitos de paginação por seção (`50` cards por página, teto abaixo de `QLAYOUTSIZE_MAX`), barra de busca textual insensível a caixa/acentos na barra superior do `PainelCuradoria`, construção *lazy* O(página) e alinhamento das ações em lote por score na seção `2. Betas Não Revisados` com o filtro ativo.

## Impact

- `coleta_de_betas/curadoria/painel_curadoria.py` e `coleta_de_betas/curadoria/painel_curadoria_test.py`: barra de busca textual, componente/controles de paginação nas 4 seções Expando, construção O(página) de specs/cards e testes comportamentais cobrindo paginação, busca textual, recuo automático de página vazia, ações em lote filtradas e responsividade (`< 8 ms`) com `9.000+` rejeitados sem sobreposição de geometria.
- `editor/controllers/croqui_controller.py` e `editor/controllers/croqui_controller_test.py`: suporte opcional a filtro de índices/chaves explícitas (ou predicado de conjunto filtrado) nas ações em lote de `betas_nao_revisados` para preservar atomicidade em 1 `CmdMacro` quando houver busca textual ativa.
- Sem alterações em `beta.proto`, `curadoria_betas.yaml`, ferramentas MCP ou pipeline de compilação.
