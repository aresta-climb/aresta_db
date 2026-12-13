# Design

## Context

Veja `proposal.md` para a motivação completa. Na implementação atual de `coleta_de_betas/curadoria/painel_curadoria.py`:
- As 4 seções (`SecaoExpansivelCuradoria`) vivem empilhadas em `QVBoxLayout` (`layout_secoes`) dentro de um único `QScrollArea`.
- O motor C++ do `QVBoxLayout` no Qt6 impõe `QLAYOUTSIZE_MAX = 524.287 px` (`INT_MAX / 256 / 16`). Com `CardBetaCuradoria` fixado em `112 px` + `8 px` de espaçamento (`120 px`), qualquer seção com mais de `4.369` itens sofre compressão do stride vertical pelo `qGeomCalc` (para `9.019` itens, `~59 px` por card) enquanto `setFixedHeight(112)` impede o widget de encolher — gerando sobreposição visual de `53 px` em todos os cards.
- Além disso, expandir `4. Betas Rejeitados` cria `9.019` dicionários/closures `functools.partial` de uma vez e enfileira `1.803` fatias `QTimer.singleShot(0)` consecutivas instanciando `~54.114` `QWidget`s sob QSS em cascata, e `_limpar_layout()` remove widgets com `layout.takeAt(0)` (`O(N²)` em `QBoxLayout`).

## Goals / Non-Goals

**Goals:**
- Garantir invariante física dura por seção: no máximo `tamanho_pagina` cards instanciados por seção (`TAMANHO_PAGINA_CURADORIA = 50`, `~6.000 px << 524.287 px`), eliminando qualquer possibilidade de estouro de `QLAYOUTSIZE_MAX`.
- Manter abertura, expansão de `4. Betas Rejeitados`, digitação na busca, troca de página e clique individual abaixo do orçamento de meio frame (`< 8 ms` na thread principal, Princípio IX).
- Filtrar instantaneamente as 4 seções por texto normalizado (sem acentos e case-insensitive) preservando total compatibilidade com o contrato `(escalada_uid, url)` atual.
- Garantir que os botões em lote da seção `2. Betas Não Revisados` processem exatamente os itens filtrados em todas as páginas filtradas dessa seção em 1 `CmdMacro`.

**Non-Goals:**
- Alterar o schema Protobuf (`beta.proto`), o formato de `curadoria_betas.yaml` ou deduplicar URLs entre escaladas diferentes.
- Substituir as 4 seções Expando por sub-abas ou reescrever `CardBetaCuradoria` com `QStyledItemDelegate` / `QPainter`.

## Decisions

1. **Paginação por seção com barra dedicada reutilizável (`BarraPaginacaoSecao`) em vez de `QListView` ou sub-abas**
   - *Escolha*: Criar um widget leve `BarraPaginacaoSecao(QFrame)` inserido no topo de cada uma das 4 seções (oculto automaticamente quando `total_filtrado <= tamanho_pagina`), expondo `btn_anterior`, `label_pagina` (`Mostrando X–Y de N (Página P de T)`) e `btn_proxima`, além do parâmetro `tamanho_pagina: int = TAMANHO_PAGINA_CURADORIA` (`50`) no construtor de `PainelCuradoria`.
   - *Alternativas consideradas*:
     - `QListView` + `QStyledItemDelegate`: exigiria scroll aninhado dentro do `QScrollArea` ou reescrita de todo o painel e pintura manual via `QPainter`, perdendo `QPushButton` e `QLabel` reais usados pelos testes comportamentais e pelo Robô Caótico.
     - Botão incremental `"Carregar mais"`: acumularia widgets indefinidamente caso acionado repetidas vezes e continuaria sujeito a `QLAYOUTSIZE_MAX`.

2. **Coleta em duas fases (Referências leves O(N) -> Especificações de Card O(página))**
   - *Escolha*: Durante `atualizar_visualizacao()`, varrer os objetos Protobuf coletando apenas tuplas leves e filtrando pelo termo normalizado (`normalizar_texto_busca`: `unicodedata.normalize("NFKD", ...)` removendo marcas combinantes + `.casefold()`). A criação de dicionários `spec` e `functools.partial(...)` ocorre **exclusivamente** para a fatia `itens_filtrados[inicio:fim]` (`<= 50` itens), e para a seção `4. Betas Rejeitados` a materialização de cards ocorre apenas quando `secao_rejeitados.esta_expandida()` for `True` (quando recolhida, calcula apenas a contagem filtrada/total para o título).
   - *Racional*: Reduz de `9.019` para `<= 50` alocações de `dict`/`partial` e reconciliações de `QWidget`, e em `_limpar_layout` a remoção passa a usar `layout.takeAt(layout.count() - 1)` (`O(1)` por remoção no vetor interno do `QBoxLayout`).

3. **Normalização e escopo da barra de busca textual**
   - *Escolha*: Adicionar `self.campo_busca = QLineEdit()` (`setClearButtonEnabled(True)`) na `barra_superior` do `PainelCuradoria`. A função pura `normalizar_texto_busca(texto: str) -> str` remove diacríticos e normaliza caixa uma única vez para o termo buscado e para os metadados por escalada (`nome_escalada`, `nome_setor`), verificando correspondência rápida em título, URL, rótulo da fonte, via/setor e (quando presentes) justificativa LLM e snippets. Qualquer alteração em `campo_busca` ou `combo_escalada` reseta os índices de página das 4 seções para `0`.

4. **Alinhamento atômico das ações em lote da seção `2. Betas Não Revisados` com o filtro ativo**
   - *Escolha*: Estender `CroquiController.aprovar_betas_nao_revisados_por_score` e `rejeitar_betas_nao_revisados_por_score` com o parâmetro opcional `alvos_filtrados: set[tuple[str, int]] | None = None` (`(escalada_uid, indice_em_betas_nao_revisados)`). Quando não há busca textual ativa, `PainelCuradoria` passa `alvos_filtrados=None` (caminho rápido existente por `escalada_uid`); quando há busca textual ativa, passa o conjunto exato dos pares `(uid, idx_orig)` filtrados na seção 2 (em todas as suas páginas), garantindo 100% de consistência entre o número exibido no botão e os itens afetados em um único `CmdMacro`.

```mermaid
flowchart TD
    A["Evento: carregar_dados / mutação / busca / troca de página"] --> B["Filtra tuplas leves nas 4 seções<br/>(combo_escalada + normalizar_texto_busca)"]
    B --> C["Ajusta página corrente P em [0, total_paginas - 1]<br/>e atualiza títulos e BarraPaginacaoSecao"]
    C --> D["Fatia apenas itens[inicio:fim] (<= 50)"]
    D --> E["Constrói specs + reconcilia até 50 CardBetaCuradoria<br/>(Seção 4 apenas se expandida)"]
```

## Risks / Trade-offs

- **[Risco] Custo de `unicodedata.normalize` repetido para `9.000+` itens a cada tecla digitada** → **Mitigação**: Quando `termo_busca` estiver vazio (`""`), pular integralmente qualquer normalização de texto (`O(1)`); quando preenchido, pré-calcular o texto normalizado de `info` (`via + setor`) por `escalada_uid` (`338` vias em vez de `9.019` itens) e testar primeiro substring direta em `casefold()` ou normalizar sob demanda em `< 3 ms`.
- **[Risco] Índice de página ficar fora de alcance após rejeitar/restaurar itens na última página** → **Mitigação**: Clampar sempre `pagina_atual = min(pagina_atual, max(0, total_paginas - 1))` antes de fatiar `itens_filtrados`.
