# editor-navegacao-pico Specification

## Purpose

Fornece a aba visual `Navegação` no Editor Aresta e o Wizard interativo de pré-integração de arquivos `.gpx` para construir, limpar, validar e vincular o grafo de trilhas, estacionamentos, destinos e marcos do pico sobre camadas vetoriais, topográficas e de satélite opcional por usuário.

## Requirements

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

### Requirement: Wizard Interativo de Pré-Integração de Arquivos GPX
Ao importar arquivos `.gpx`, o Editor MUST abrir um Wizard de *staging* reutilizando o mesmo motor de canvas, exibindo o grafo existente esmaecido (`~40%`) sob a proposta (trechos inéditos, absorvidos, anéis de *snap* e waypoints) e permitindo editar, cortar e excluir partes antes de integrar em um único `QUndoCommand`.

#### Scenario: Limpeza de trecho indesejado de rodovia dentro do Wizard antes de integrar
- **WHEN** o usuário importa no Wizard um `.gpx` que contém sobra de gravação de carro na rodovia além do estacionamento, recorta/deleta a sobra no canvas do Wizard e clica em `"Integrar ao Mapa"`
- **THEN** apenas a trilha limpa e seus vínculos são fundidos ao grafo principal do pico em um único macro reversível com `Desfazer (Ctrl+Z)`

#### Scenario: Cancelamento do Wizard sem mutar o croqui
- **WHEN** o usuário edita elementos no Wizard de pré-integração e clica em `"Cancelar"` ou fecha o diálogo
- **THEN** nenhuma alteração é aplicada ao `CroquiModel` nem empilhada na `QUndoStack`

### Requirement: Edição Topológica de Trechos e Bifurcações com Undo/Redo
O canvas de `Navegação` (e do Wizard) MUST renderizar e desenhar trechos em Spline Centripetal Catmull-Rom ($\alpha = 0.5$), exibir alças intermediárias apenas sob seleção, deformar curvas e bifurcações em tempo real durante o arraste e suportar *snap* magnético, Tesoura e `Juntar Trechos`, consolidando cada operação em um único `QUndoCommand`.

#### Scenario: Movimentação conjunta de bifurcação conectada
- **WHEN** três `TrechoNavegacao` se encontram na mesma coordenada `E7` e o usuário arrasta o nó da bifurcação para uma nova posição
- **THEN** as extremidades conectadas dos três trechos (e eventual ponto/marco ancorado ali) deformam suas splines suavemente em tempo real durante todo o arraste e consolidam um único comando reversível na pilha Undo ao soltar o botão do mouse

#### Scenario: Ocultação de alças intermediárias em repouso e exibição ao selecionar trecho
- **WHEN** um trecho de navegação possui múltiplos vértices intermediários
- **THEN** em estado de repouso o canvas exibe apenas a curva spline limpa e os anéis de bifurcação, revelando as alças arrastáveis dos vértices intermediários somente quando o trecho é selecionado

### Requirement: Seleção em Lote e Classificação Semântica de Pontos
O canvas MUST suportar seleção múltipla (`Shift+Clique` e retângulo *rubber-band*) com exclusão atômica (`Delete`) e classificação semântica de pontos entre `EstacionamentoPico`, `PontoDestinoEscalada` (vinculado por `alvo_uid`) e `MarcoNavegacao` (com descrição e foto WebP) via `QUndoCommand`.

#### Scenario: Exclusão em lote por seleção retangular
- **WHEN** o usuário arrasta um retângulo de seleção abrangendo múltiplos vértices ou trechos e pressiona `Delete`
- **THEN** os elementos selecionados são removidos atomicamente em um único `QUndoCommand` reversível

### Requirement: Resolução Obrigatória de Conflitos de Waypoints em Ponto Único
Quando houver conflito textual entre waypoints importados no mesmo local (`<= 12m`), o Editor MUST exibir apenas um único ponto sinalizado no mapa e na fila lateral, permitindo escolher uma versão candidata ou consolidar um texto único e descartando as variantes temporárias via `QUndoCommand`.

#### Scenario: Consolidação de variantes conflitantes em um único MarcoNavegacao ou Destino
- **WHEN** o usuário seleciona um ponto sinalizado com conflito contendo duas descrições distintas de bifurcação, unifica o texto no painel de resolução e confirma
- **THEN** as variantes conflitantes são descartadas, o indicador de conflito desaparece e resta apenas um único ponto limpo persistido no modelo

### Requirement: Camada de Satélite Online Multi-Provedor com Supersampling e Cache Inteligente
O Editor SHALL disponibilizar `Satélite Online` com `Bing Aerial` como padrão pré-integrado e `Esri World Imagery` como opção integrada sem chave de API, carregando até `z = 23` por *supersampling* sem frestas de grade, travando automaticamente no maior nível com dados reais, reutilizando tiles finos em cache no *unzoom* curto, exibindo atribuição no rodapé e aceitando URL `http://`/`https://` customizada.

#### Scenario: Ativação imediata em um clique com provedor padrão Bing Aerial e atribuição visível
- **WHEN** o colaborador marca `Satélite Online` na aba `Navegação` ou no Wizard de pré-integração GPX sem nenhuma configuração prévia
- **THEN** o Editor carrega imediatamente em segundo plano os tiles `Bing Aerial` via QuadKey para a janela visível sem frestas brancas entre tiles, oculta o preenchimento translúcido de vegetação sobre a foto, exibe a atribuição da Microsoft/Bing no rodapé do mapa e não grava nenhuma imagem na pasta `database/` do croqui

#### Scenario: Refinamento dinâmico por supersampling, reuso em unzoom e trava automática no zoom máximo
- **WHEN** o usuário aproxima o mapa até níveis profundos (até `z = 23`) onde o servidor retorna ausência de dados (`HTTP 404/204` ou cartão *placeholder* de indisponibilidade) e em seguida afasta o zoom (`unzoom` de `1` ou `2` níveis)
- **THEN** o Editor antecipa a subida de nível em zooms intermediários reduzindo suavemente os tiles nítidos, trava no maior zoom com imagem real interpolando o ancestral em cache sem mostrar blocos de aviso e, ao afastar o zoom sobre área já inspecionada em maior detalhe, reutiliza e redimensiona os tiles filhos já em cache de sessão sem requisitar novamente a rede

#### Scenario: Alternância entre provedores pré-integrados (Bing e Esri) e URL HTTP/HTTPS customizada
- **WHEN** o colaborador abre o diálogo discreto de configuração de fonte de satélite, alterna entre `Bing Aerial`, `Esri World Imagery` ou informa uma URL `http://`/`https://` customizada (`{q}`, `{z}/{x}/{y}` ou `{tms_y}`)
- **THEN** o Editor valida o esquema e os placeholders, persiste a escolha apenas nas preferências locais do usuário, limpa os caches de sessão para recarregar os tiles do novo provedor e atualiza o rodapé de atribuição conforme a fonte ativa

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
