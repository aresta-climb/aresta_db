# editor-dados-arvore Specification

## Purpose
Permite a visualização, navegação hierárquica e manipulação estrutural (adição, remoção, reordenação e migração) das mensagens e entidades do croqui na árvore de dados.
## Requirements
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
- **THEN** o sistema SHALL exibir opções de menu para adicionar diretamente cada um dos seus sub-elementos elegíveis (ex: "Adicionar Setor ou Grupo...", "Adicionar Escalada...", "Adicionar Subpágina...").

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
- **AND** sob cada seção `SecaoPaginas`, suas `subpaginas` aparecem diretamente como filhos seguidas por `+ Adicionar Subpágina`, sem nó intermediário `"Subpáginas"`.

#### Scenario: Edição do conteúdo base da seção ao selecionar Regras, Explorar ou Comunidade
- **WHEN** o usuário seleciona `Regras`, `Explorar` ou `Comunidade` na árvore de dados
- **THEN** o painel à direita SHALL exibir uma nota explicativa contextual daquela seção no aplicativo, o editor Markdown de `Conteúdo da Seção` e o cartão `Subpáginas` com o botão `+ Adicionar Subpágina`
- **AND** editar o conteúdo base ou adicionar uma subpágina em um croqui ainda sem `paginas` definido grava atomicamente via histórico de Undo/Redo sem erro de mensagem órfã.

### Requirement: Transparência de Wrappers de Arquivo
O sistema SHALL esconder os wrappers e mensagens marcadas com `MensagemFormatoUi.ONEOF` do usuário, exibindo e editando a sub-mensagem ou campo ativo diretamente. Ao criar ou inicializar um novo elemento de uma mensagem que inclui um `oneof`, o sistema SHALL selecionar automaticamente o campo com `oneof_default` se presente, ou solicitar a escolha caso contrário.

#### Scenario: Visualização e Edição de um nó Arquivo ou ONEOF
- **WHEN** a árvore ou o formulário encontram uma mensagem anotada com `MensagemFormatoUi.ONEOF`
- **THEN** o sistema SHALL apresentar as propriedades da sub-mensagem ou campo ativo referenciado como se fossem filhos diretos, omitindo a escolha estrutural do `oneof` em si.

#### Scenario: Salvamento de um nó Arquivo
- **WHEN** os dados de um sub-proto dentro de um wrapper de arquivo são modificados
- **THEN** o sistema SHALL assegurar que a sub-mensagem resultante seja salva em seu próprio arquivo externo, e o campo no `croqui.proto` principal seja configurado com a string de `caminho`, deixando a opção `conteudo` vazia/não definida.

#### Scenario: Criação de Novo Elemento com oneof_default
- **WHEN** o usuário adiciona um novo elemento que contém um `oneof` e um dos campos deste `oneof` possui a anotação `[(aresta.oneof_default) = true]`
- **THEN** o sistema SHALL pré-selecionar e inicializar esse campo por padrão.

#### Scenario: Criação de Novo Elemento Sem oneof_default
- **WHEN** o usuário adiciona um novo elemento que contém um `oneof` sem nenhuma opção marcada com `[(aresta.oneof_default) = true]`
- **THEN** o sistema SHALL exibir um diálogo para que o usuário escolha qual das opções do `oneof` deseja criar.

### Requirement: Suporte Visual para Formatos Quadrados
O sistema do editor SHALL renderizar os campos da mensagem `BoundingQuadrado` perfeitamente em modo inline, mantendo a responsividade e estilo da árvore de propriedades sem a necessidade de lógicas especiais para cada formato visual.

#### Scenario: Visualização do BoundingQuadrado
- **WHEN** um Ponto de Interesse contiver a marcação de `quadrado`
- **THEN** o editor exibirá as propriedades relativas (`x`, `y`, `lado`) de forma inline abaixo do nó expansível do ponto de interesse.

### Requirement: Reordenação de Elementos por Arrastar e Soltar
O sistema SHALL permitir que itens pertencentes a campos repetidos elegíveis na árvore de dados (como setores ou grupos em um pico, e setores em um grupo) sejam reordenados através de interação de arrastar e soltar (drag-and-drop).
A interface da árvore SHALL exibir um indicador visual de inserção (linha horizontal entre os itens) durante o arraste e despachar o comando de histórico `CmdMoverRepeated` ao soltar o item na nova posição, garantindo total reversibilidade via Undo/Redo conforme o princípio de edições via histórico.

#### Scenario: Reordenação de setor dentro da mesma lista
- **WHEN** o usuário arrasta um setor e o solta em uma nova posição entre outros setores da mesma lista repetida
- **THEN** o sistema SHALL reordenar o setor na coleção, atualizar a exibição da árvore com a nova ordenação e empilhar o comando de reordenação no histórico.

#### Scenario: Desfazer e refazer reordenação via arrastar e soltar
- **WHEN** o usuário executa uma reordenação por arrastar e soltar e em seguida aciona a ação de Desfazer (Undo)
- **THEN** o sistema SHALL restaurar o item para sua posição e índice anteriores na árvore e no Protobuf.

### Requirement: Migração Hierárquica de Setores
O sistema SHALL permitir a migração hierárquica de setores entre diferentes elementos pais na árvore de dados através de interação de arrastar e soltar:
- De um `Pico` (`setores_ou_grupos`) para dentro de um `Grupo` (`setores`).
- De dentro de um `Grupo` (`setores`) para a raiz de um `Pico` (`setores_ou_grupos`).
- Entre dois `Grupos` distintos do mesmo pico ou croqui.

Toda migração hierárquica SHALL ser executada como um comando atômico no histórico de Undo/Redo (`CmdMigrarSetor`), transferindo os dados da mensagem `ArquivoSetor` entre os containers e atualizando os metadados de nome de arquivo (`caminho_novo`) de forma consistente.
Ao concluir a soltura, o grupo de destino SHALL ser expandido automaticamente e o setor migrado SHALL ser selecionado na árvore e exibido no painel de formulário.

#### Scenario: Mover setor da raiz do Pico para dentro de um Grupo
- **WHEN** o usuário arrasta um setor pertencente à raiz do Pico e o solta sobre um nó de Grupo (ou entre os setores desse grupo)
- **THEN** o sistema SHALL remover o `SetorOuGrupo` do Pico, inserir o `ArquivoSetor` na lista `setores` do Grupo de destino, atualizar a extensão de metadados `caminho_novo` adicionando o prefixo do grupo (`grupo_{slug_grupo}_{nome_arquivo}`), expandir o grupo e selecionar o setor.

#### Scenario: Mover setor de dentro de um Grupo para a raiz do Pico
- **WHEN** o usuário arrasta um setor pertencente a um Grupo e o solta na raiz do Pico (entre setores ou grupos do Pico)
- **THEN** o sistema SHALL remover o `ArquivoSetor` do Grupo, envelopá-lo em um `SetorOuGrupo`, inseri-lo na lista `setores_ou_grupos` do Pico, atualizar `caminho_novo` removendo o prefixo do grupo, e selecionar o setor na árvore.

#### Scenario: Mover setor entre dois Grupos distintos
- **WHEN** o usuário arrasta um setor de um Grupo de origem e o solta em um Grupo de destino diferente
- **THEN** o sistema SHALL transferir o `ArquivoSetor` para a lista `setores` do Grupo de destino e atualizar `caminho_novo` substituindo o prefixo do grupo anterior pelo prefixo do novo grupo.

#### Scenario: Desfazer e refazer migração de setor
- **WHEN** o usuário aciona Desfazer (Undo) após uma migração hierárquica de setor
- **THEN** o sistema SHALL retornar o setor à sua lista de origem e índice original, restaurar o valor anterior de `caminho_novo` e atualizar a árvore atomicamente.

### Requirement: Prevenção de Conflitos e Colisões de Arquivos na Migração
O sistema SHALL verificar previamente se o nome de arquivo calculado para o setor (`caminho_novo`) entra em colisão com qualquer arquivo já existente fisicamente no croqui ou agendado em memória por outro item.
Se houver colisão de nomes, o sistema SHALL abortar imediatamente o drop, cancelar a movimentação, manter o item na posição original sem poluir a pilha de Undo/Redo e exibir um diálogo de aviso ao usuário (`QMessageBox.warning`).

#### Scenario: Abortar soltura em caso de arquivo conflitante
- **WHEN** o usuário tenta soltar um setor cujo novo nome de arquivo resultante já existe no croqui
- **THEN** o sistema SHALL rejeitar o evento de soltura, manter o setor em sua posição original e exibir uma caixa de diálogo informando sobre a duplicidade de arquivo.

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

### Requirement: Migração de Escaladas entre Setores por Arrastar e Soltar
O sistema SHALL permitir a migração de itens `Escalada` entre diferentes `Setor` na árvore de dados via arrastar e soltar (drag-and-drop), suportando soltura entre escaladas do setor de destino, antes de `+ Adicionar Escalada`, sobre o nó agrupador `Escaladas` ou diretamente sobre o nó `Setor`. A operação SHALL ser executada atomicamente no histórico de Undo/Redo preservando o `uid` e imagens em RAM, expandindo o destino e selecionando a escalada migrada.

#### Scenario: Mover escalada de um setor para posição específica entre escaladas de outro setor
- **WHEN** o usuário arrasta uma `Escalada` de um `Setor` de origem e a solta entre duas escaladas (ou antes de `+ Adicionar Escalada`) de um `Setor` de destino distinto
- **THEN** o sistema SHALL remover a escalada do setor de origem e inseri-la no índice correspondente do setor de destino em um único comando de histórico (`CmdMacro`), preservando seu `uid` e selecionando a escalada na nova posição.

#### Scenario: Mover escalada soltando diretamente sobre um nó de Setor ou agrupador Escaladas
- **WHEN** o usuário arrasta uma `Escalada` de um `Setor` de origem e a solta diretamente sobre o nó de outro `Setor` ou sobre o seu nó agrupador `Escaladas`
- **THEN** o sistema SHALL inserir a escalada ao final da lista `escaladas` do setor de destino via histórico de Undo/Redo, expandir o setor de destino e selecionar a escalada migrada.

#### Scenario: Desfazer e refazer migração de escalada entre setores
- **WHEN** o usuário aciona Desfazer (Undo) após migrar uma escalada entre setores via arrastar e soltar
- **THEN** o sistema SHALL remover a escalada do setor de destino e restaurá-la ao setor e índice originais, mantendo a árvore sincronizada.

### Requirement: Diferenciação Visual de Nós e Expandos Puros Não Selecionáveis
A árvore de dados SHALL diferenciar visualmente (ícone `QtAwesome` em `DecorationRole`, cor em `ForegroundRole`, fonte em `FontRole` e contador `(N)`) entidades editáveis, expandos puros e nós `+ Adicionar ...`. Expandos puros SHALL omitir `ItemIsSelectable` (mantendo `ItemIsEnabled | ItemIsDropEnabled`), e clicar neles SHALL apenas alternar expandir/recolher sem limpar o formulário aberto.

#### Scenario: Clique em expando puro alterna expansão sem limpar o formulário ativo
- **WHEN** o usuário está editando `Croqui` (ou um `Setor`) no formulário à direita e clica sobre o nó expando puro `Setores ou grupos (N)` ou `Escaladas (M)`
- **THEN** o expando puro não recebe seleção (`ItemIsSelectable` ausente), alterna seu estado expandido/recolhido na árvore e mantém intacto o formulário aberto à direita.

#### Scenario: Distinção visual entre editável, expando puro e ação virtual de adição
- **WHEN** a árvore de dados renderiza `Croqui`, `Regras`, `Setores ou grupos (2)` e `+ Adicionar Setor ou Grupo`
- **THEN** cada categoria fornece `DecorationRole` (`QIcon` não nulo), `ForegroundRole` distinto para expando puro (`#57606a`) e ação virtual (`#2b579a`), e `FontRole` itálico apenas para `+ Adicionar ...`.

### Requirement: Migração de Páginas entre Seções por Arrastar e Soltar
O sistema SHALL permitir arrastar e soltar uma `PaginaTexto` para reordenar na mesma `SecaoPaginas` ou mover entre `Regras`, `Explorar` e `Comunidade` (soltando sobre `SecaoPaginas`, entre `PaginaTexto` ou antes de `+ Adicionar Subpágina`), executando atomicamente via `CmdMacro` (Undo/Redo), preservando `uid` e metadados `.md`, expandindo o destino e selecionando a página movida.

#### Scenario: Mover PaginaTexto de Explorar para Comunidade soltando sobre o nó Comunidade
- **WHEN** o usuário arrasta uma `PaginaTexto` de `Explorar` e a solta diretamente sobre o nó `Comunidade`
- **THEN** o sistema SHALL remover a página de `paginas.explorar.subpaginas` e inseri-la ao final de `paginas.comunidade.subpaginas` em um único `CmdMacro`, preservando seu `uid` e metadados de arquivo, expandindo `Comunidade` e selecionando a página na nova posição.

#### Scenario: Desfazer migração de PaginaTexto entre seções via Undo
- **WHEN** o usuário aciona Desfazer (Undo) após mover uma `PaginaTexto` de `Regras` para `Explorar`
- **THEN** o sistema SHALL remover a página de `paginas.explorar.subpaginas` e restaurá-la à posição original em `paginas.regras.subpaginas` com o mesmo `uid` e metadados de arquivo intactos.

