# Spec Delta

## MODIFIED Requirements

### Requirement: Exibição da Árvore de Dados do Croqui
A árvore SHALL listar com indentação de `12px` apenas sub-mensagens anotadas com `SEPARADO` ou `ONEOF` (omitindo `INVISIVEL`), renderizando sob a raiz `Croqui` agrupadores ("expando") com `+ Adicionar [Tipo de Item]` mesmo vazios. Toda mutação estrutural e reordenação SHALL operar via `QUndoStack`, fazendo flush preventivo de edições coalescidas e ressincronizando as referências das instâncias Protobuf nos nós descendentes.

#### Scenario: Carregamento Inicial da Árvore Compacta
- **WHEN** a página de Editor de Dados é aberta
- **THEN** o sistema SHALL renderizar a árvore de dados com uma indentação compacta de 12px exibindo `Botões` e `Setores ou Grupos` diretamente sob o nó raiz `Croqui`, sem nó intermediário de `Picos`.

#### Scenario: Visualização de Expandos e Nós Virtuais em Coleções Vazias
- **WHEN** uma mensagem estrutural (ex: `Croqui`, `Grupo` ou `Setor`) possui uma coleção repetida elegível com 0 elementos
- **THEN** o sistema SHALL renderizar o nó agrupador (expando) correspondente na árvore contendo o nó virtual `+ Adicionar [Item]`.

#### Scenario: Visualização do Nó Virtual de Adição Rápida
- **WHEN** uma lista de campos repetidos de mensagens é expandida na árvore
- **THEN** o sistema SHALL incluir um nó virtual `+ Adicionar [Item]` abaixo do último item da coleção (ou como único filho se a lista estiver vazia).

#### Scenario: Adição Rápida via Nó Virtual com Histórico
- **WHEN** o usuário seleciona ou clica no nó virtual `+ Adicionar [Item]`
- **THEN** o sistema SHALL empilhar um comando de adição no histórico de Undo/Redo, criar o novo item na lista da mensagem pai, reconstruir a árvore mantendo o estado de expansão, expandir até o novo item e selecioná-lo automaticamente na árvore.

#### Scenario: Menu de Contexto - Adição em Nó Agrupador
- **WHEN** o usuário clica com o botão direito sobre um nó agrupador (expando) da árvore
- **THEN** o sistema SHALL exibir um menu de contexto com a opção "Adicionar [Item]".

#### Scenario: Menu de Contexto - Adição em Nó Estrutural Pai
- **WHEN** o usuário clica com o botão direito sobre um nó de mensagem estrutural pai (ex: `Croqui`, `Grupo` ou `Setor`)
- **THEN** o sistema SHALL exibir opções de menu para adicionar diretamente cada um dos seus sub-elementos elegíveis (ex: "Adicionar Setor ou Grupo...", "Adicionar Escalada...").

#### Scenario: Menu de Contexto - Remoção e Reordenação
- **WHEN** o usuário clica com o botão direito sobre um item pertencente a um campo repetido na árvore
- **THEN** o sistema SHALL exibir um menu contendo as opções:
  * "Excluir Item" (para remover o elemento correspondente via comando de histórico).
  * "Mover para Cima" (para reordená-lo decrementando seu índice).
  * "Mover para Baixo" (para reordená-lo incrementando seu índice).
- **AND** o menu de contexto SHALL ser funcional e persistente, sobrevivendo a flutuações e re-layouts da árvore no Qt.

#### Scenario: Remoção de item recém-adicionado
- **WHEN** o usuário adiciona um novo item na árvore e em seguida clica em "Excluir item"
- **THEN** o sistema SHALL excluir o item corretamente, não importando eventuais re-layouts em plano de fundo que ocorram antes ou durante a exibição do menu de contexto.

#### Scenario: Reordenação de Item Preserva Integridade e Capacidade de Edição
- **WHEN** o usuário aciona "Mover para Cima" ou "Mover para Baixo" em um item da árvore de dados
- **THEN** o sistema SHALL atualizar a posição do item na árvore via histórico de Undo/Redo
- **AND** atualizar as referências internas de mensagens do nó movido e de seus sub-nós (descendentes) para as novas instâncias ativas do Protobuf
- **AND** permitir que o item e suas sub-mensagens sejam editados sem lançar erros de mensagem órfã.

#### Scenario: Flush Preventivo de Edições Pendentes ao Reordenar
- **WHEN** o usuário aciona a reordenação de um item enquanto houver edições pendentes agendadas em temporizadores de coalescência
- **THEN** o sistema SHALL consolidar e descarregar imediatamente as edições pendentes antes de efetuar o movimento na coleção do Protobuf.

### Requirement: Migração Hierárquica de Setores
O sistema SHALL permitir migrar setores via drag-and-drop entre a raiz do `Croqui` (`setores_ou_grupos`) e `Grupo` (`setores`), ou entre dois `Grupos` do mesmo croqui, executando um comando atômico de histórico (`CmdMigrarSetor`) que transfere `ArquivoSetor`, atualiza `caminho_novo`, expande o destino e seleciona o setor migrado.

#### Scenario: Mover setor da raiz do Pico para dentro de um Grupo
- **WHEN** o usuário arrasta um setor pertencente à raiz do `Croqui` e o solta sobre um nó de `Grupo` (ou entre os setores desse grupo)
- **THEN** o sistema SHALL remover o `SetorOuGrupo` do `Croqui`, inserir o `ArquivoSetor` na lista `setores` do `Grupo` de destino, atualizar a extensão de metadados `caminho_novo` adicionando o prefixo do grupo (`grupo_{slug_grupo}_{nome_arquivo}`), expandir o grupo e selecionar o setor.

#### Scenario: Mover setor de dentro de um Grupo para a raiz do Pico
- **WHEN** o usuário arrasta um setor pertencente a um `Grupo` e o solta na raiz do `Croqui` (entre setores ou grupos do `Croqui`)
- **THEN** o sistema SHALL remover o `ArquivoSetor` do `Grupo`, envelopá-lo em um `SetorOuGrupo`, inseri-lo na lista `setores_ou_grupos` do `Croqui`, atualizar `caminho_novo` removendo o prefixo do grupo, e selecionar o setor na árvore.

#### Scenario: Mover setor entre dois Grupos distintos
- **WHEN** o usuário arrasta um setor de um Grupo de origem e o solta em um Grupo de destino diferente
- **THEN** o sistema SHALL transferir o `ArquivoSetor` para a lista `setores` do Grupo de destino e atualizar `caminho_novo` substituindo o prefixo do grupo anterior pelo prefixo do novo grupo.

#### Scenario: Desfazer e refazer migração de setor
- **WHEN** o usuário aciona Desfazer (Undo) após uma migração hierárquica de setor
- **THEN** o sistema SHALL retornar o setor à sua lista de origem e índice original, restaurar o valor anterior de `caminho_novo` e atualizar a árvore atomicamente.

### Requirement: Validação Visual de Operações Inválidas de Soltura
O sistema SHALL validar o schema Protobuf durante o arraste e exibir `Qt.DropAction.IgnoreAction` em alvos ilegais, proibindo soltar `Grupo` sobre `Grupo`/`Setor`, `Setor` como filho de `Setor`, `Escalada` sobre `Grupo`/`Croqui`/`Botao` ou fora de `escaladas`, e arrastar nós virtuais de adição ou agrupadores (expandos).

#### Scenario: Bloqueio visual ao arrastar Grupo sobre outro Grupo
- **WHEN** o usuário tenta arrastar um Grupo sobre outro nó de Grupo
- **THEN** o sistema SHALL indicar ação proibida e ignorar a soltura.

#### Scenario: Bloqueio visual ao arrastar Escalada sobre Grupo ou entre Setores
- **WHEN** o usuário tenta arrastar uma Escalada sobre um nó de Grupo ou entre dois Setores na lista da raiz do Croqui
- **THEN** o sistema SHALL indicar ação proibida e ignorar a soltura.
