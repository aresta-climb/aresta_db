## MODIFIED Requirements

### Requirement: Exibição da Árvore de Dados do Croqui
A árvore de dados SHALL exibir mensagens `SEPARADO` e `ONEOF`, ocultar mensagens `TRANSPARENTE` (promovendo seus filhos sob o pai), listar `subpaginas` de `SecaoPaginas` diretamente sem expando intermediário, usar expandos com contador `Nome (N)` e nós virtuais `+ Adicionar [Item]` nas demais listas, indentar em 12px, suportar Protobuf moderno e executar mutações via Undo/Redo sincronizando referências sem nós órfãos.

#### Scenario: Carregamento Inicial da Árvore Compacta
- **WHEN** a página de Editor de Dados é aberta
- **THEN** o sistema SHALL renderizar a árvore de dados com uma indentação compacta de 12px.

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
- **WHEN** o usuário clica com o botão direito sobre um nó agrupador (expando) ou `SecaoPaginas` da árvore
- **THEN** o sistema SHALL exibir um menu de contexto com a opção "Adicionar [Item]".

#### Scenario: Menu de Contexto - Adição em Nó Estrutural Pai
- **WHEN** o usuário clica com o botão direito sobre um nó de mensagem estrutural pai (ex: `Grupo`, `Setor`, `Croqui`, `SecaoPaginas`)
- **THEN** o sistema SHALL exibir opções de menu para adicionar diretamente cada um dos seus sub-elementos elegíveis (ex: "Adicionar Setor ou Grupo...", "Adicionar Escalada...", "Adicionar Página...").

#### Scenario: Menu de Contexto - Remoção e Reordenação
- **WHEN** o usuário clica com o botão direito sobre um item pertencente a um campo repetido na árvore
- **THEN** o sistema SHALL exibir um menu contendo as opções "Excluir item", "Mover para Cima" e "Mover para Baixo", sobrevivendo a re-layouts da árvore no Qt.

#### Scenario: Remoção de item recém-adicionado
- **WHEN** o usuário adiciona um novo item na árvore e em seguida clica em "Excluir item"
- **THEN** o sistema SHALL excluir o item corretamente, não importando eventuais re-layouts em plano de fundo que ocorram antes ou durante a exibição do menu de contexto.

#### Scenario: Reordenação de Item Preserva Integridade e Capacidade de Edição
- **WHEN** o usuário aciona "Mover para Cima" ou "Mover para Baixo" em um item da árvore de dados
- **THEN** o sistema SHALL atualizar a posição do item na árvore via histórico de Undo/Redo, atualizar as referências internas de mensagens do nó movido e de seus descendentes para as instâncias ativas do Protobuf e permitir edição sem erros de mensagem órfã.

#### Scenario: Flush Preventivo de Edições Pendentes ao Reordenar
- **WHEN** o usuário aciona a reordenação de um item enquanto houver edições pendentes agendadas em temporizadores de coalescência
- **THEN** o sistema SHALL consolidar e descarregar imediatamente as edições pendentes antes de efetuar o movimento na coleção do Protobuf.

#### Scenario: Promoção transparente de Regras, Explorar e Comunidade diretamente sob Croqui
- **WHEN** a página de Editor de Dados é aberta para qualquer croqui (mesmo sem `paginas` preenchido)
- **THEN** o sistema SHALL renderizar `Regras`, `Explorar` e `Comunidade` diretamente como filhos de `Croqui` antes de `Setores ou grupos`, sem exibir nó `"Páginas do Croqui"` na árvore nem no formulário de `Croqui`
- **AND** sob cada seção `SecaoPaginas`, suas `subpaginas` aparecem diretamente como filhos seguidas por `+ Adicionar Página`, sem nó intermediário `"Subpáginas"`.

#### Scenario: Edição do conteúdo base da seção ao selecionar Regras, Explorar ou Comunidade
- **WHEN** o usuário seleciona `Regras`, `Explorar` ou `Comunidade` na árvore de dados
- **THEN** o painel à direita SHALL exibir uma nota explicativa contextual daquela seção no aplicativo, o editor Markdown de `Conteúdo da Seção` e o cartão `Subpáginas` com o botão `+ Adicionar Página`
- **AND** editar o conteúdo base ou adicionar uma subpágina em um croqui ainda sem `paginas` definido grava atomicamente via histórico de Undo/Redo sem erro de mensagem órfã.

### Requirement: Validação Visual de Operações Inválidas de Soltura
O sistema SHALL validar as regras do schema Protobuf durante o arraste e exibir `Qt.DropAction.IgnoreAction` sobre alvos ilegais, proibindo aninhamento inválido de `Grupo`/`Setor`, soltura de `Escalada` fora de `escaladas`, soltura de `PaginaTexto` fora de `SecaoPaginas`/`subpaginas` e arraste de nós virtuais, expandos ou `SecaoPaginas`.

#### Scenario: Bloqueio visual ao arrastar Grupo sobre outro Grupo
- **WHEN** o usuário tenta arrastar um Grupo sobre outro nó de Grupo
- **THEN** o sistema SHALL indicar ação proibida e ignorar a soltura.

#### Scenario: Bloqueio visual ao arrastar Escalada sobre Grupo ou entre Setores
- **WHEN** o usuário tenta arrastar uma Escalada sobre um nó de Grupo ou entre dois Setores na lista do Croqui
- **THEN** o sistema SHALL indicar ação proibida e ignorar a soltura.

#### Scenario: Bloqueio visual ao arrastar PaginaTexto sobre Setor ou Grupo
- **WHEN** o usuário tenta arrastar uma `PaginaTexto` sobre um nó de `Setor`, `Grupo` ou entre `Escaladas`
- **THEN** o sistema SHALL indicar ação proibida e ignorar a soltura.

## ADDED Requirements

### Requirement: Diferenciação Visual de Nós e Expandos Puros Não Selecionáveis
A árvore de dados SHALL diferenciar visualmente (ícone `QtAwesome` em `DecorationRole`, cor em `ForegroundRole`, fonte em `FontRole` e contador `(N)`) entidades editáveis, expandos puros e nós `+ Adicionar ...`. Expandos puros SHALL omitir `ItemIsSelectable` (mantendo `ItemIsEnabled | ItemIsDropEnabled`), e clicar neles SHALL apenas alternar expandir/recolher sem limpar o formulário aberto.

#### Scenario: Clique em expando puro alterna expansão sem limpar o formulário ativo
- **WHEN** o usuário está editando `Croqui` (ou um `Setor`) no formulário à direita e clica sobre o nó expando puro `Setores ou grupos (N)` ou `Escaladas (M)`
- **THEN** o expando puro não recebe seleção (`ItemIsSelectable` ausente), alterna seu estado expandido/recolhido na árvore e mantém intacto o formulário aberto à direita.

#### Scenario: Distinção visual entre editável, expando puro e ação virtual de adição
- **WHEN** a árvore de dados renderiza `Croqui`, `Regras`, `Setores ou grupos (2)` e `+ Adicionar Setor ou Grupo`
- **THEN** cada categoria fornece `DecorationRole` (`QIcon` não nulo), `ForegroundRole` distinto para expando puro (`#57606a`) e ação virtual (`#2b579a`), e `FontRole` itálico apenas para `+ Adicionar ...`.

### Requirement: Migração de Páginas entre Seções por Arrastar e Soltar
O sistema SHALL permitir arrastar e soltar uma `PaginaTexto` para reordenar na mesma `SecaoPaginas` ou mover entre `Regras`, `Explorar` e `Comunidade` (soltando sobre `SecaoPaginas`, entre `PaginaTexto` ou antes de `+ Adicionar Página`), executando atomicamente via `CmdMacro` (Undo/Redo), preservando `uid` e metadados `.md`, expandindo o destino e selecionando a página movida.

#### Scenario: Mover PaginaTexto de Explorar para Comunidade soltando sobre o nó Comunidade
- **WHEN** o usuário arrasta uma `PaginaTexto` de `Explorar` e a solta diretamente sobre o nó `Comunidade`
- **THEN** o sistema SHALL remover a página de `paginas.explorar.subpaginas` e inseri-la ao final de `paginas.comunidade.subpaginas` em um único `CmdMacro`, preservando seu `uid` e metadados de arquivo, expandindo `Comunidade` e selecionando a página na nova posição.

#### Scenario: Desfazer migração de PaginaTexto entre seções via Undo
- **WHEN** o usuário aciona Desfazer (Undo) após mover uma `PaginaTexto` de `Regras` para `Explorar`
- **THEN** o sistema SHALL remover a página de `paginas.explorar.subpaginas` e restaurá-la à posição original em `paginas.regras.subpaginas` com o mesmo `uid` e metadados de arquivo intactos.
