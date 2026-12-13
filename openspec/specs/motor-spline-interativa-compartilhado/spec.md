# motor-spline-interativa-compartilhado Specification

## Purpose

Fornece primitivas visuais e geométricas reutilizáveis de splines interativas Catmull-Rom, detecção de colisão de rótulos em espaço de tela e seções colapsáveis em sanfona compartilhadas entre o Editor de Mapas e o Editor de Navegação.

## Requirements

### Requirement: Motor Gráfico Compartilhado de Splines Catmull-Rom Interativas
O sistema SHALL fornecer utilitários e itens gráficos compartilhados entre os editores vetoriais do aplicativo para construir caminhos cúbicos a partir de Splines Centripetal Catmull-Rom ($\alpha = 0.5$), calcular áreas de colisão estritas ao longo do traço (*hit-stroke*), renderizar halos luminosos de seleção sem caixa delimitadora retangular e atualizar rascunhos elásticos em tempo real durante o movimento do cursor.

#### Scenario: Recálculo instantâneo da curva spline ao mover um vértice
- **WHEN** um vértice de uma linha vetorial é arrastado para uma nova posição em qualquer editor integrado
- **THEN** o caminho cúbico da spline conectada atualiza sua geometria em tempo real passando exatamente pela nova posição do vértice sem reconstruir itens não relacionados da cena

#### Scenario: Pré-visualização elástica da spline durante desenho de novo traçado
- **WHEN** o usuário adiciona ao menos um ponto em modo de desenho e move o cursor antes de confirmar o próximo ponto
- **THEN** o rascunho exibe a curva spline projetada até a posição atual do cursor (com ajuste magnético quando aplicável) e permite desfazer apenas o último nó adicionado antes de finalizar

### Requirement: Supressão Determinística de Colisões de Rótulos em Espaço de Tela
O sistema SHALL avaliar os retângulos projetados em coordenadas de tela dos rótulos de marcadores segundo uma ordem estrita de prioridade semântica, ocultando automaticamente os textos que colidirem com marcadores ou rótulos já visíveis de maior prioridade no nível de zoom atual, enquanto preserva todos os pinos visíveis.

#### Scenario: Afastamento de zoom com múltiplos marcadores próximos
- **WHEN** múltiplos marcadores rotulados projetam caixas sobrepostas no nível de zoom atual
- **THEN** o sistema mantém visíveis os rótulos de maior prioridade (como itens selecionados, sob cursor, conflitos ou estacionamentos) e oculta os rótulos colidentes de menor prioridade sem ocultar seus pinos

#### Scenario: Revelação imediata de rótulo completo ao selecionar ou passar o cursor
- **WHEN** o usuário posiciona o cursor sobre um marcador cujo rótulo estava oculto ou truncado, ou o seleciona
- **THEN** o rótulo daquele marcador passa à prioridade máxima e é exibido integralmente sem truncamento

### Requirement: Seção Lateral Colapsável em Sanfona com Abertura Reativa
O sistema SHALL disponibilizar um componente reutilizável de seção expansível em sanfona com cabeçalho clicável, indicador direcional (`▶`/`▼`) e resumo numérico, suportando recolhimento automático quando vazia/concluída e expansão automática quando surgirem itens ativos, respeitando alternância manual pelo usuário.

#### Scenario: Recolhimento automático quando vazia e abertura ao receber pendência
- **WHEN** uma seção colapsável inicia sem itens ativos (contagem zero) e posteriormente recebe um item ativo ou seleção contextual
- **THEN** a seção permanece fechada enquanto vazia e expande automaticamente seu conteúdo assim que o estado ativo surge
