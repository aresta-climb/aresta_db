# editor-navegacao-pico Specification

## Purpose

Fornece a aba visual `Navegação` no Editor Aresta e o Wizard interativo de pré-integração de arquivos `.gpx` para construir, limpar, validar e vincular o grafo de trilhas, estacionamentos, destinos e marcos do pico sobre camadas vetoriais, topográficas e de satélite opcional por usuário.

## Requirements

### Requirement: Visão Interativa da Aba Navegação com Camadas e Painel de Diagnóstico
A aba `Navegação` (`PaginaNavegacao`) SHALL apresentar canvas geográfico interativo (zoom, pan e camadas `Base OSM`, `Curvas 10m/50m` e `Satélite Online`), ações assíncronas em `QThread` e painel lateral direito com inspetor, fila de conflitos de waypoints e status dos setores/grupos (`Conectado` vs. `Ilhado/Pendente`).

#### Scenario: Identificação visual imediata de setores conectados e pendentes no painel lateral
- **WHEN** o usuário abre a aba `Navegação` de um pico com setores vinculados à malha conectada ao estacionamento e setores ainda sem vínculo ou desconectados
- **THEN** o painel lateral lista cada setor/grupo distinguindo visualmente os conectados dos pendentes/ilhados e permite clicar para focar ou vincular no mapa

#### Scenario: Sincronização em segundo plano de OSM e relevo Terrarium com cancelamento
- **WHEN** o usuário aciona `"Baixar Base OSM + Relevo"` na aba `Navegação`
- **THEN** a coleta roda em worker assíncrono exibindo progresso real e opção de cancelamento e, ao concluir, empilha um único `QUndoCommand` atualizando a base vetorial, as curvas de `10m`/`50m` e a altimetria dos trechos

### Requirement: Wizard Interativo de Pré-Integração de Arquivos GPX
Ao importar arquivos `.gpx`, o Editor MUST abrir um Wizard de *staging* reutilizando o mesmo motor de canvas, exibindo o grafo existente esmaecido (`~40%`) sob a proposta (trechos inéditos, absorvidos, anéis de *snap* e waypoints) e permitindo editar, cortar e excluir partes antes de integrar em um único `QUndoCommand`.

#### Scenario: Limpeza de trecho indesejado de rodovia dentro do Wizard antes de integrar
- **WHEN** o usuário importa no Wizard um `.gpx` que contém sobra de gravação de carro na rodovia além do estacionamento, recorta/deleta a sobra no canvas do Wizard e clica em `"Integrar ao Mapa"`
- **THEN** apenas a trilha limpa e seus vínculos são fundidos ao grafo principal do pico em um único macro reversível com `Desfazer (Ctrl+Z)`

#### Scenario: Cancelamento do Wizard sem mutar o croqui
- **WHEN** o usuário edita elementos no Wizard de pré-integração e clica em `"Cancelar"` ou fecha o diálogo
- **THEN** nenhuma alteração é aplicada ao `CroquiModel` nem empilhada na `QUndoStack`

### Requirement: Edição Topológica de Trechos e Bifurcações com Undo/Redo
O canvas de `Navegação` (e do Wizard) MUST suportar desenho de trechos, *snap* magnético em vértices e segmentos, arraste conjunto das extremidades conectadas em bifurcação, ferramenta Tesoura (`Dividir Trecho`) e ação `Juntar Trechos` adjacentes compatíveis, registrando toda mutação via `QUndoCommand`.

#### Scenario: Movimentação conjunta de bifurcação conectada
- **WHEN** três `TrechoNavegacao` se encontram na mesma coordenada `E7` e o usuário arrasta o nó da bifurcação para uma nova posição
- **THEN** as extremidades conectadas dos três trechos (e eventual ponto/marco ancorado ali) movem-se juntas preservando a igualdade exata `E7` e registrando um único comando no histórico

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

### Requirement: Camada Opcional de Satélite Online por Cota Individual do Usuário (BYOK)
O Editor MUST não embarcar chave global de API comercial de satélite, solicitando e salvando apenas nas preferências locais do colaborador sua chave pessoal (`Azure Maps / Bing Aerial` ou template compatível) ao ativar `Satélite Online`, usando tiles apenas em sessão sem persistir imagens no croqui.

#### Scenario: Ativação inicial da camada de satélite configurando chave local do usuário
- **WHEN** o colaborador ativa o toggle `Satélite Online` sem chave configurada localmente e informa sua chave pessoal do Azure Maps
- **THEN** o Editor salva a chave apenas nas preferências locais do sistema operacional do usuário, renderiza os tiles de satélite sob os vetores com cache de sessão e não grava nenhum arquivo nem credencial na pasta `database/` do croqui
