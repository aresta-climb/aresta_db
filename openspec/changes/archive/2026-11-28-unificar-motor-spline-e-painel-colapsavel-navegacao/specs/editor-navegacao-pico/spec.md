# Spec Delta

## MODIFIED Requirements

### Requirement: Visão Interativa da Aba Navegação com Camadas e Painel de Diagnóstico
A aba `Navegação` (`PaginaNavegacao`) SHALL exibir duas colunas com o canvas geográfico amplo à esquerda e um painel direito único em três sanfonas (`Conflitos de Waypoint`, `Inspetor da Seleção` e `Setores e Grupos do Pico`) que ficam fechadas quando vazias ou concluídas e abrem automaticamente em pendências ou seleção, além do download assíncrono modal de OSM e relevo.

#### Scenario: Identificação visual imediata de setores conectados e pendentes no painel lateral
- **WHEN** o usuário abre a aba `Navegação` de um pico com setores vinculados à malha conectada ao estacionamento e setores ainda sem vínculo ou desconectados
- **THEN** a seção `Setores e Grupos do Pico` no painel direito inicia aberta listando cada setor/grupo e distinguindo visualmente os conectados dos pendentes/ilhados, permitindo clicar para focar ou vincular no mapa

#### Scenario: Seções laterais fechadas quando não há conflitos, seleção ativa ou setores pendentes
- **WHEN** o pico aberto possui zero conflitos de waypoint, nenhum elemento selecionado no canvas e todos os setores/grupos já conectados ao estacionamento
- **THEN** as três sanfonas do painel lateral direito permanecem recolhidas exibindo apenas seus cabeçalhos compactos de resumo, maximizando a área visível do mapa

#### Scenario: Sincronização em segundo plano de OSM e relevo Terrarium com cancelamento
- **WHEN** o usuário aciona `"Baixar Base OSM + Relevo"` na aba `Navegação`
- **THEN** a coleta roda em diálogo modal assíncrono exibindo progresso real e opção de cancelamento e, ao concluir, empilha um único `QUndoCommand` atualizando a base vetorial, as curvas de `10m`/`50m` e a altimetria dos trechos

### Requirement: Edição Topológica de Trechos e Bifurcações com Undo/Redo
O canvas de `Navegação` (e do Wizard) MUST renderizar e desenhar trechos em Spline Centripetal Catmull-Rom ($\alpha = 0.5$), exibir alças intermediárias apenas sob seleção, deformar curvas e bifurcações em tempo real durante o arraste e suportar *snap* magnético, Tesoura e `Juntar Trechos`, consolidando cada operação em um único `QUndoCommand`.

#### Scenario: Movimentação conjunta de bifurcação conectada
- **WHEN** três `TrechoNavegacao` se encontram na mesma coordenada `E7` e o usuário arrasta o nó da bifurcação para uma nova posição
- **THEN** as extremidades conectadas dos três trechos (e eventual ponto/marco ancorado ali) deformam suas splines suavemente em tempo real durante todo o arraste e consolidam um único comando reversível na pilha Undo ao soltar o botão do mouse

#### Scenario: Ocultação de alças intermediárias em repouso e exibição ao selecionar trecho
- **WHEN** um trecho de navegação possui múltiplos vértices intermediários
- **THEN** em estado de repouso o canvas exibe apenas a curva spline limpa e os anéis de bifurcação, revelando as alças arrastáveis dos vértices intermediários somente quando o trecho é selecionado

## ADDED Requirements

### Requirement: Seleção Direta, Menus de Contexto e Controle de Sobreposição de Rótulos no Canvas
Todos os elementos semânticos do grafo (`TrechoNavegacao`, vértices selecionados, `EstacionamentoPico`, `PontoDestinoEscalada` e `MarcoNavegacao`, incluindo seus rótulos visíveis) MUST responder a clique esquerdo (abrindo e populando a sanfona `Inspetor da Seleção` à direita), arraste interativo com *snap* magnético, menu de contexto por clique direito (`QMenu`) para edição/exclusão rápida e supressão automática de sobreposição de rótulos conforme o nível de zoom.

#### Scenario: Clique direto sobre o rótulo ou pino de um Destino de setor
- **WHEN** o usuário clica com o botão esquerdo sobre o pino ou o texto de um destino (ex.: `"Setor Micos"`)
- **THEN** o destino fica selecionado em destaque no canvas e a seção `Inspetor da Seleção` abre automaticamente no painel direito exibindo o vínculo do setor e suas ações de edição

#### Scenario: Edição e ações topológicas via Menu de Contexto com botão direito
- **WHEN** o usuário clica com o botão direito sobre um trecho, vértice, estacionamento, destino ou marco no canvas de navegação
- **THEN** um menu contextual exibe as ações cabíveis àquele elemento (como alterar modalidade/vínculo, inserir ou remover nó, dividir trecho, continuar nova trilha ou excluir) despachando a mutação escolhida via `QUndoCommand`

#### Scenario: Supressão de sobreposição de rótulos ao afastar o zoom
- **WHEN** o usuário afasta o zoom em uma região densa contendo dezenas de destinos e marcos próximos
- **THEN** o canvas oculta automaticamente os rótulos textuais colidentes de menor prioridade mantendo os pinos visíveis, e revela o texto completo de qualquer pino ao passar o cursor ou selecioná-lo
