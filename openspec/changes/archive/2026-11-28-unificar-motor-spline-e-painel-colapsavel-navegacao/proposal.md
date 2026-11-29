# Proposal

## Why

Na aba `Navegação` do Editor Aresta, a divisão atual em três colunas mantém painéis vazios abertos permanentemente e comprime a área útil do mapa, enquanto no canvas os rótulos se sobrepõem em zoom afastado, os destinos/marcos não respondem a cliques nem possuem menus de contexto, o arraste de nós só atualiza ao soltar o mouse e o traçado usa polilinhas secas em vez de reutilizar a experiência fluida de splines já existente no Editor de Mapas. Unificar o motor interativo de splines entre os dois editores e concentrar todas as ferramentas laterais num único painel direito colapsável devolve área máxima ao mapa e entrega edição vetorial em tempo real consistente em todo o aplicativo.

## What Changes

- **Extração de motor visual compartilhado (`Library-First`)**: Extrai primitivas gráficas reutilizáveis de Spline Centripetal Catmull-Rom (`QPainterPath` cúbico, *hit-testing* estrito por `QPainterPathStroker`, pintura de halo de seleção sem caixa tracejada, rascunho elástico em tempo real e componente de seção colapsável em sanfona) para `editor/views/componentes/`, integrando-as tanto em `WidgetEditorMapas` quanto em `CanvasGeograficoNavegacao` sem regressão nos testes existentes.
- **Layout de 2 colunas com Painel Lateral Direito Único em Sanfonas**: Remove o painel esquerdo da aba `Navegação`, deixando o canvas ocupar toda a metade esquerda/central e concentrando à direita três seções colapsáveis (`SecaoExpansivelPainel`) que permanecem fechadas (`▶`) quando zeradas/concluídas e abrem automaticamente (`▼`) quando acionadas ou com pendências:
  1. `Conflitos de Waypoint` (fechada quando `0`; abre automaticamente quando `> 0`).
  2. `Inspetor da Seleção` (fechada quando nada está selecionado; abre automaticamente ao clicar em `Trecho`, `Destino`, `Marco` ou `Estacionamento`, exibindo os campos específicos daquele tipo).
  3. `Setores e Grupos do Pico` (fechada quando 100% conectados; abre automaticamente quando há setores sem destino ou ilhados).
- **Supressão automática de colisão de rótulos (*Screen-Space Decluttering*)**: Aplica cálculo determinístico de caixas em espaço de tela ordenado por prioridade (`Selecionado/Hover` > `Conflito` > `Estacionamento` > `Destino` > `Marco`), ocultando textos colidentes em zoom afastado (preservando os pinos visíveis), truncando títulos longos em repouso com pílula translúcida de contraste e revelando o texto integral sob *hover* ou seleção.
- **Itens interativos clicáveis, arraste ao vivo a 60fps e Menus de Contexto (`QMenu`)**: Transforma trechos, alças de vértices, destinos, estacionamentos e marcos (incluindo seus rótulos de texto) em itens gráficos interativos clicáveis e arrastáveis em tempo real:
  - Renderização e desenho de trilhas em Spline Centripetal Catmull-Rom (`alfa=0.5`), exibindo alças de vértices intermediários apenas quando o trecho está selecionado (mantendo em repouso a curva limpa, bifurcações e pinos).
  - Arraste ao vivo (`ItemPositionChange`) de vértices, bifurcações soldadas e pinos recalcula instantaneamente as splines conectadas sem limpar a cena e consolida um único `QUndoCommand` ao soltar o mouse.
  - Clique com botão direito sobre `Trecho`, `Vértice/Nó`, `Destino`, `Marco` ou `Estacionamento` abre `QMenu` contextual para editar propriedades, trocar modalidade/setor vinculado, inserir/remover nó, dividir/continuar trilha ou excluir.

## Capabilities

### New Capabilities
- `motor-spline-interativa-compartilhado`: Componentes gráficos e geométricos reutilizáveis (`QPainterPath` de Spline Catmull-Rom, *hit-stroke* estrito, halo de seleção, rascunho elástico em tempo real, supressão de colisão de rótulos em tela e seção colapsável em sanfona) compartilhados entre o Editor de Mapas e o Editor de Navegação.

### Modified Capabilities
- `editor-navegacao-pico`: Reestrutura a aba `Navegação` para layout de duas colunas com painel direito único em sanfonas auto-colapsáveis, *decluttering* automático de rótulos por zoom/prioridade, itens clicáveis com menus de contexto (`QMenu`), desenho/renderização em splines Catmull-Rom com alças visíveis sob seleção e arraste interativo em tempo real.

## Impact

- **Novos módulos (`1:1` com `*_test.py`)**:
  - `editor/views/componentes/motor_spline_interativa.py` e `editor/views/componentes/motor_spline_interativa_test.py`
  - `editor/views/componentes/secao_expansivel_painel.py` e `editor/views/componentes/secao_expansivel_painel_test.py`
- **Módulos refatorados/atualizados**:
  - `editor/views/widget_editor_mapas.py` (passa a delegar construção de `QPainterPath` spline, *hit-stroke* e pintura de halo ao `motor_spline_interativa.py`, preservando 100% da suíte `widget_editor_mapas_test.py`).
  - `editor/views/canvas_geografico_navegacao.py` e `editor/views/canvas_geografico_navegacao_test.py`
  - `editor/views/widget_editor_navegacao.py` e `editor/views/widget_editor_navegacao_test.py`
  - `editor/controllers/navegacao_controller.py` e `editor/controllers/navegacao_controller_test.py` (suporte a inserção/remoção individual de nó em trecho para menus de contexto)
  - `editor/views/README.md`
- **Compatibilidade de Dados**: Nenhuma alteração quebra o contrato Protobuf (`MapaNavegacaoPico` continua persistindo `TrechoNavegacao.pontos` em `E7`).
