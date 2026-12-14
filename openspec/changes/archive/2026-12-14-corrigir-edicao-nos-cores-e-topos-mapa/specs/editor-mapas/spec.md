# Spec Delta

## MODIFIED Requirements

### Requirement: Seletor de Cores de Alto Contraste para Elementos do Mapa
O sistema SHALL fornecer seletor visual de cores (paleta de alto contraste, cor personalizada e restauração para o padrão, via `QUndoCommand`) para linhas, nós visíveis de linha e formas geométricas do mapa. Para nós de linha, a cor efetiva SHALL ser `no.cor` se definida ou `linha.cor` se ausente (sem fallback `#FFD600`), preservando o padrão vermelho para `CRUX` e fundo `#1A1A1A` para círculos identificadores quando `no.cor` estiver ausente, bem como a cor e `preenchido` após `hoverLeaveEvent` e `remover_destaque_pois`.

#### Scenario: Alteração de Cor de Traçado
- **WHEN** o usuário seleciona uma nova cor na paleta para uma linha existente
- **THEN** o sistema SHALL atualizar a cor da linha e de seus marcadores sem cor própria (incluindo `TOP_PARADA` e `PARADA_INTERMEDIARIA`) na cena imediatamente e registrar o comando de alteração de cor na pilha de histórico.

#### Scenario: Alteração de Cor Individual de Nó via Menu de Contexto
- **WHEN** o usuário clica com o botão direito sobre um nó visível de linha (ex.: `TOP_PARADA`, `PARADA_INTERMEDIARIA`, `PROTECAO_FIXA`, `CRUX`, `CIRCULO_IDENTIFICADOR`, `SETA_DIRECIONAL`) e seleciona uma cor no submenu `"Mudar Cor"`
- **THEN** o sistema SHALL gravar `cor` exclusivamente naquele `NoTrajeto` via `QUndoCommand` e renderizar o símbolo com a cor escolhida sem alterar a cor da linha pai nem dos demais nós.

#### Scenario: Restauração de Cor do Nó para a Cor da Linha
- **WHEN** o usuário seleciona `"Cor da Linha (Padrão)"` no submenu `"Mudar Cor"` de um nó que possuía `cor` customizada
- **THEN** o sistema SHALL limpar o campo `cor` daquele `NoTrajeto` via `QUndoCommand` e voltar a renderizar o símbolo herdando `linha.cor` (ou vermelho `#FF1744` para `CRUX` e fundo `#1A1A1A` para círculos identificadores).

#### Scenario: Alteração de Cor de Formas Geométricas via Menu de Contexto
- **WHEN** o usuário clica com botão direito sobre um círculo, retângulo, quadrado ou polígono e seleciona uma cor da paleta ou uma cor personalizada
- **THEN** o sistema SHALL atualizar visualmente a borda e o preenchimento da forma geométrica na cena imediatamente, além das alças de vértices no caso de polígonos, e registrar a alteração no histórico de comandos (`QUndoStack`).

#### Scenario: Restauração da Cor Padrão do Sistema
- **WHEN** o usuário seleciona a opção "Padrão do Sistema" no submenu de cores de uma forma geométrica
- **THEN** o sistema SHALL remover a cor customizada do elemento, restaurar as cores originais da geometria (verde para círculos/retângulos e azul para polígonos, respeitando `preenchido`) e registrar a alteração no histórico de comandos.

#### Scenario: Preservação de Cor Customizada após Hover e Destaque de Referência
- **WHEN** um Ponto de Interesse possui cor customizada (ex: `#000000` ou `#808080`) e o cursor do mouse sai do elemento ou de um card de referência na barra lateral
- **THEN** o sistema SHALL restaurar a cor customizada e o estilo de preenchimento configurados no POI em vez de sobrescrevê-lo com verde padrão.

#### Scenario: Desfazer e Refazer Alteração de Cor
- **WHEN** o usuário executa desfazer (Undo) ou refazer (Redo) após alterar a cor de uma forma geométrica ou de um nó de linha
- **THEN** o sistema SHALL atualizar a renderização do elemento na cena imediatamente para refletir a cor correspondente ao estado restaurado.

### Requirement: Manipulação e Alteração de Tipos de Nós com Undo/Redo
O sistema SHALL permitir selecionar, mover, alterar o tipo e remover nós de linhas no Editor de Mapas via `QUndoStack`. Converter para `PASSAGEM` SHALL limpar `raio`, `rotulo`, `tamanho_fonte` e `cor` e renderizar sempre com raio fixo `4px`; trocar entre famílias incompatíveis SHALL resetar `raio` sem preencher `rotulo` com `uid`. Em linhas com `<= 2` nós, a ação de remoção e `Delete`/`Backspace` no nó SHALL oferecer e executar a deleção da linha inteira.

#### Scenario: Movimentação de Nó de Traçado com Recálculo em Tempo Real
- **WHEN** o usuário clica e arrasta uma alça de nó de uma linha existente na cena
- **THEN** o sistema SHALL recalcular a spline suave continuamente durante o arrasto e, ao soltar o botão do mouse, registrar o comando de movimentação de nó na pilha de histórico.

#### Scenario: Alteração de Tipo de Nó via Menu de Contexto
- **WHEN** o usuário clica com botão direito sobre um nó da linha e seleciona um tipo semântico (ex: "Proteção Fixa", "Crux", "Parada / Top")
- **THEN** o sistema SHALL atualizar a renderização do nó para o ícone correspondente com a escala adequada ao novo tipo e registrar a modificação no modelo via comando de histórico.

#### Scenario: Conversão de Círculo Identificador para Invisível (PASSAGEM)
- **WHEN** o usuário altera um nó do tipo `CIRCULO_IDENTIFICADOR` (inclusive com `raio` customizado, `rotulo`, `tamanho_fonte` e `cor`) para `PASSAGEM` (`Invisível (Curva)`)
- **THEN** o sistema SHALL remover `raio`, `rotulo`, `tamanho_fonte` e `cor` do nó no modelo Protobuf via `QUndoCommand` e renderizá-lo imediatamente como um ponto discreto de `4px` no editor, sem permanecer como círculo grande e sem reservar seu rótulo antigo na numeração do setor.

#### Scenario: Remoção de Nó em Linha com Mais de 2 Nós
- **WHEN** uma linha possui 3 ou mais nós e o usuário aciona `"Remover este Nó"` no menu de contexto ou pressiona `Delete`/`Backspace` com o nó selecionado
- **THEN** o sistema SHALL remover o nó selecionado, recalcular a spline e registrar a alteração no histórico.

#### Scenario: Deleção da Linha Inteira ao Remover Nó em Linha com 2 Nós
- **WHEN** uma linha possui apenas 2 nós e o usuário abre o menu de contexto de um nó ou pressiona `Delete`/`Backspace` com o nó selecionado
- **THEN** o menu de contexto SHALL exibir `"Deletar Linha Inteira"` em vez de `"Remover este Nó"` e acionar essa ação (ou a tecla `Delete`/`Backspace`) SHALL deletar o POI da linha inteira via `QUndoCommand` reversível.

#### Scenario: Inserção de Nó Intermediário
- **WHEN** o usuário clica com o botão direito sobre um segmento da linha e seleciona "Inserir Nó"
- **THEN** o sistema SHALL inserir um novo nó de `PASSAGEM` nas coordenadas clicadas, recalcular a spline e registrar a alteração no histórico.

### Requirement: Preservação de POIs Não-Linha e Reversibilidade Atômica no Undo/Redo
O sistema SHALL garantir que operações de criação ou edição de rotas preservem intactos todos os demais pontos de interesse existentes (incluindo círculos, retângulos e os nós finais de todas as demais linhas não fatiadas do mapa), sem alterar automaticamente tipos ou rótulos finais de outras rotas, e permitindo que o histórico (`QUndoStack`) reverta a adição de forma limpa.

#### Scenario: Adição de nova rota preservando finais de outras rotas no mapa
- **WHEN** o usuário adiciona uma nova rota em um mapa que já possui outras linhas com símbolos finais configurados (ex.: `TOP_PARADA [XX]`, `CIRCULO_IDENTIFICADOR`, `SETA_DIRECIONAL`)
- **THEN** o sistema SHALL manter inalterados o tipo, o rótulo, o raio e a cor dos nós finais de todas as demais linhas do mapa.

#### Scenario: Adição de nova rota em mapa contendo círculos ou outros POIs pré-existentes
- **WHEN** o usuário adiciona uma nova rota em um mapa que já contém círculos ou retângulos intercalados antes da nova linha
- **THEN** o sistema SHALL preservar intactos todos os círculos e retângulos existentes sem sobrescrever nenhum item por descompasso de índices.

#### Scenario: Desfazer atômico de rota sem deixar traçados órfãos na tela
- **WHEN** o usuário aciona Desfazer (Undo) após adicionar uma nova rota
- **THEN** todos os elementos visuais daquela rota SHALL ser imediatamente removidos da cena gráfica (`QGraphicsScene`), sem deixar traçados órfãos visíveis e restaurando o estado original de todos os demais POIs do mapa.

### Requirement: Redimensionamento Interativo e em Lote de Nós e Espessura de Linhas
O sistema SHALL permitir redimensionar nós visíveis de linha (`tipo != PASSAGEM`) via `Ctrl + arrastar` no mapa, escalando o símbolo por `raio` (e fonte automática) via histórico. O painel lateral SHALL fornecer sliders em lote (`-50%` a `+50%`) para `Nós de Linha` (ignorando nós `PASSAGEM`) e `Espessura de Linhas`, atualizando também posição e fonte nos sliders de `Retângulos` e `Quadrados`.

#### Scenario: Redimensionamento de nó de linha com Ctrl + arrastar
- **WHEN** o usuário segura `Ctrl`, clica e arrasta sobre qualquer nó visível de uma linha (`CIRCULO_IDENTIFICADOR`, `PROTECAO_FIXA`, `PARADA_INTERMEDIARIA`, `TOP_PARADA`, `CRUX`, `PROTECAO_MOVEL`, `SETA_DIRECIONAL`, etc.)
- **THEN** o sistema SHALL redimensionar o raio visual do nó (e o tamanho da fonte quando automático) em tempo real durante o arraste e registrar um único comando reversível no `QUndoStack` ao soltar o mouse.

#### Scenario: Redimensionamento em lote de Nós de Linha e Espessura de Linhas via sliders
- **WHEN** o usuário move e solta o slider bulk de `Nós de Linha` ou `Espessura Linhas` no painel lateral
- **THEN** o sistema SHALL escalar em tempo real os raios apenas dos nós visíveis (`tipo != PASSAGEM`) — mantendo nós `PASSAGEM` intactos sem gravar `raio` — ou a espessura de todas as linhas do mapa ativo, registrar as alterações agrupadas em `CmdMacro` no histórico e retornar o slider para `0%`.

#### Scenario: Atualização de texto e reset do slider bulk de Quadrados e Retângulos
- **WHEN** o usuário move e solta os sliders bulk de `Retângulos` ou `Quadrados`
- **THEN** o sistema SHALL atualizar em tempo real a posição e o tamanho da fonte automática dos textos visíveis durante o arraste e resetar ambos os sliders e rótulos percentuais para `0%` ao soltar.

## REMOVED Requirements

### Requirement: Desambiguação Seletiva de Topos Sob Demanda Topológica
**Reason:** A reescrita automática e global de nós finais de rotas no mapa sobrescrevia símbolos configurados manualmente (como `TOP_PARADA [XX]` em vias esportivas) e introduzia mutações inesperadas em outras linhas ao adicionar uma nova rota.
**Migration:** Os autores definem explicitamente os tipos e rótulos dos nós finais no menu de contexto de cada nó, sem mutações automáticas em rotas alheias.
