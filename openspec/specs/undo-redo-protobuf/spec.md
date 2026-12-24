# undo-redo-protobuf Specification

## Purpose
Especificar os comandos canônicos e legados de Undo/Redo sobre modelos Protobuf e buffers em memória no Editor Aresta, assegurando deserialização 100% lazy, resolução e canonização tardia por `UID`, preservação de `oneof` e simetria determinística.
## Requirements
### Requirement: Comandos de Edição Protobuf Genericos
O sistema SHALL encapsular e restringir a criação e execução de comandos granulares (`QUndoCommand`) estritamente à camada de `commands/` coordenados pelos `controllers/` e ferramentas MCP. A interface do usuário (View) na aba de Dados NÃO PODE criar e empilhar comandos diretamente ou mutar propriedades. Todas as alterações de campos singulares (escalares primitivos, renomeações de entidades, submensagens singulares, seleção/limpeza de `oneof`, extensão `ext_metadados_arquivo` e substituição de item por índice em lista `repeated`) SHALL ser realizadas pelo comando canônico unificado `CmdAlterarCampo` em `editor/commands/comandos_protobuf.py`, guiado por introspecção do `DESCRIPTOR` Protobuf (Reflection). Na serialização e deserialização de `CmdAlterarCampo`, todos os metadados de transição de `oneof` (variante anterior, valor da variante anterior, variante nova e valor da variante nova) SHALL ser integralmente preservados, e a inferência da modalidade via `DESCRIPTOR` SHALL ocorrer de forma tardia no momento da execução caso o comando tenha sido carregado do diário. Todos os comandos canônicos derivados de `ComandoEditor` SHALL definir um rótulo textual descritivo não vazio (`QUndoCommand.text()`) no momento de sua instanciação. Quando uma mutação aplicada por `CmdAlterarCampo` (nas modalidades `primitivo`, `submensagem`, `oneof` ou `extensao`, seja em `executar_redo()` ou `undo()`), `CmdAdicionarRepeated.undo()` ou `CmdRemoverRepeated.executar_redo()` limpar o último campo preenchido de uma submensagem singular opcional que não pertença a um `oneof` (deixando `ListFields()` vazio), o sistema SHALL limpar em cascata a presença da submensagem vazia na mensagem ancestral (`ClearField`), preservando a simetria determinística binária entre `Undo` e `Redo`. Ao limpar `caminho_novo` na extensão `ext_metadados_arquivo` (valor `""` ou `None`), o `CroquiModel` SHALL executar `ClearField("caminho_novo")` e remover a extensão via `ClearExtension` quando nenhum outro campo da extensão estiver preenchido, preservando `caminho_original` e `dados_json_originais` quando presentes. Ao limpar todo o texto de um editor Markdown (`WidgetEditorMarkdown`) para string vazia (`""`), a View SHALL normalizar o valor enviado ao Controller para `None` (limpeza explícita de campo/variante `oneof`), evitando comandos espúrios quando o campo já estiver ausente.

#### Scenario: Edição Primitiva em Protobuf
- **WHEN** o usuário digita em um campo gerado para um tipo String ou escalar do Protobuf (incluindo o campo `nome` de uma escalada) na View
- **THEN** a View envia a intenção ao Controller apropriado, que cria e empilha um comando `CmdAlterarCampo` (da pasta `commands/`) resolvendo automaticamente o tipo pelo `DESCRIPTOR` e capturando o valor anterior do modelo. Sucessivas digitações ininterruptas no mesmo alvo, campo e `session_id` SHALL invocar o merge (`mergeWith`) do comando para evitar inflar o histórico de desfazer letra por letra.

#### Scenario: Alteração de variante oneof ou submensagem singular via CmdAlterarCampo
- **WHEN** o usuário seleciona outra variante de um `oneof` (ex.: `tipo_escalada` ou `alvo_referencia`), limpa um `oneof` (`valor_novo=None`) ou substitui uma submensagem singular (ex.: `metadados` em `CaminhoNovo`)
- **THEN** `CmdAlterarCampo` detecta via `DESCRIPTOR` se o identificador corresponde a um `oneof` ou `MESSAGE` singular, captura o estado anterior completo (incluindo a variante ativa anterior do `oneof` ou cópia da submensagem), persiste esse estado integralmente na serialização e restaura esse estado exato ao acionar Desfazer (Undo), inclusive após fechamento e reabertura do editor

#### Scenario: Alteração de item específico de lista repeated por índice via CmdAlterarCampo
- **WHEN** `CmdAlterarCampo` recebe um `campo_nome` indexado no formato `"<campo>.<indice>"` (ex.: `"graduacoes.0"` ou `"conquistadores.1"`)
- **THEN** o comando identifica via `DESCRIPTOR` o campo `repeated`, captura o elemento na posição `<indice>` como `valor_antigo` e substitui apenas aquela posição no `executar_redo()` e no `undo()`

#### Scenario: Simetria de Undo e Redo ao editar campo de submensagem singular inicialmente ausente
- **WHEN** o usuário ou ferramenta edita um campo escalar dentro de uma submensagem singular opcional que ainda não estava presente no objeto pai (ex.: `latitude` em `Setor.localizacao_estacionamento` onde `setor.HasField("localizacao_estacionamento") == False`) e em seguida aciona Desfazer (Undo)
- **THEN** o comando limpa o campo escalar e remove a presença da submensagem vazia no objeto pai (`setor.HasField("localizacao_estacionamento") == False`), restaurando exatamente o mesmo hash de serialização binária determinística anterior à edição, e ao acionar Refazer (Redo) reaplica o valor reativando a submensagem no pai

#### Scenario: Simetria de Undo e Redo ao editar campo oneof ou extensão ext_metadados_arquivo em submensagem singular inicialmente ausente
- **WHEN** o usuário ou ferramenta edita um campo `oneof` (ex.: `ArquivoMarkdown.conteudo`) ou a extensão `ext_metadados_arquivo` (`caminho_novo`) em uma submensagem singular inicialmente ausente (ex.: `croqui.paginas.regras.conteudo` onde `HasField("paginas") == False`) e em seguida aciona Desfazer (Undo)
- **THEN** o sistema limpa a variante `oneof` ou a extensão vazia (`ClearField`/`ClearExtension`) e poda em cascata todas as submensagens ancestrais singulares que ficaram vazias (`conteudo`, `regras` e `paginas`), restaurando exatamente o mesmo hash de serialização binária determinística anterior à edição; e ao acionar Refazer (Redo) reaplica o valor reativando toda a cadeia de ancestrais

#### Scenario: Preservação de campos irmãos em ext_metadados_arquivo ao limpar caminho_novo
- **WHEN** uma mensagem possui `ext_metadados_arquivo` com `caminho_original` preenchido e o usuário define e depois desfaz `caminho_novo`
- **THEN** o sistema limpa apenas `caminho_novo` via `ClearField`, mantendo `HasExtension(ext_metadados_arquivo) == True` e preservando `caminho_original` intacto

#### Scenario: Simetria de Undo e Redo ao adicionar ou remover item repeated em submensagem singular inicialmente ausente
- **WHEN** o usuário ou ferramenta adiciona o primeiro item a uma lista `repeated` de uma submensagem singular sem `uid` inicialmente ausente (ex.: `croqui.paginas.regras.subpaginas`) e aciona Desfazer (Undo), ou remove o último item de uma seção sem outros campos via `CmdRemoverRepeated`
- **THEN** o comando remove o item e poda em cascata as submensagens ancestrais vazias (`regras` e `paginas`), preservando exatamente o mesmo hash binário determinístico anterior à adição, e ao acionar Refazer (Redo) ou desfazer a remoção restaura integralmente o item e a presença dos ancestrais

#### Scenario: Limpeza de conteúdo Markdown vazio em WidgetEditorMarkdown
- **WHEN** o usuário apaga integralmente o texto de um `WidgetEditorMarkdown` vinculado a um campo `oneof` string (`ArquivoMarkdown.conteudo`), ou digita e apaga antes de consolidar quando o campo estava ausente
- **THEN** o widget normaliza texto vazio (`""`) para `None`, não empilha comando espúrio quando o campo já estava ausente e, quando havia texto prévio, limpa o `oneof` e poda a submensagem `ArquivoMarkdown` vazia (e ancestrais vazios) de forma reversível via `Undo/Redo`

#### Scenario: Rótulo descritivo não vazio nos comandos canônicos da pilha de histórico
- **WHEN** qualquer comando canônico (`CmdAlterarCampo`, `CmdAdicionarRepeated`, `CmdRemoverRepeated`, `CmdMoverRepeated`, `CmdAlterarImagem`, `CmdAlterarAnexo` ou `CmdMacro`) é instanciado e empilhado na `QUndoStack`
- **THEN** `comando.text()` SHALL retornar uma descrição textual não vazia identificando a operação e o campo/alvo afetado

### Requirement: Proteção contra Exclusão Estrutural
O sistema SHALL suportar a reversão de comandos destrutivos que alteram a hierarquia da árvore, gerenciada pela camada MVC, utilizando `CmdRemoverRepeated` para exclusão de itens de listas `repeated` e compondo a limpeza de imagens órfãs em memória através de `CmdMacro` (`CmdRemoverRepeated` + `CmdAlterarImagem`).

#### Scenario: Remoção de item em lista repeated
- **WHEN** o usuário clica no botão "Remover" de uma sub-mensagem gerada dinamicamente na View
- **THEN** a View solicita a exclusão ao Controller correspondente
- **THEN** o Controller instancia `CmdRemoverRepeated` (diretamente ou dentro de um `CmdMacro`) que retém uma cópia profunda (`CopyFrom`) da mensagem excluída
- **WHEN** o usuário aciona Desfazer
- **THEN** o comando reinstrui o Model usando os métodos protegidos (`_adicionar_item_repeated`) a reinserir a mensagem no exato índice de onde foi removida, preservando seu `UID` original e disparando sinais de notificação para a View se atualizar

#### Scenario: Remoção e restauração de imagens em memória associadas a itens excluídos
- **WHEN** o Controller processa a remoção de um item `repeated` que referencia imagens no buffer de memória RAM não mais utilizadas em nenhum outro ponto do croqui
- **THEN** o Controller constrói e empilha um `CmdMacro` combinando `CmdRemoverRepeated` e comandos `CmdAlterarImagem(bytes_novos=None)` para cada imagem órfã
- **WHEN** a operação de remoção for desfeita (Desfazer / Undo)
- **THEN** o `CmdMacro` restaura as imagens no buffer de memória RAM via `CmdAlterarImagem`, reinsere o item na lista via `CmdRemoverRepeated` e emite os sinais de atualização da interface

### Requirement: Guarda de Integridade Estrutural nos Comandos Protobuf
O sistema SHALL validar a pertinência da mensagem alvo à árvore ativa do croqui exclusivamente na instanciação direta de qualquer comando Protobuf canônico originado por ações em tempo de execução (`CmdAlterarCampo`, `CmdAdicionarRepeated`, `CmdRemoverRepeated`, `CmdMoverRepeated`). Se uma instância de mensagem Protobuf for passada como alvo, não for o nó raiz `Croqui` e não puder ser resolvida na árvore ativa (nem por `UID` no `IndiceUidsModel` nem por caminho estrutural), o comando SHALL lançar imediatamente `ValueError`, impedindo comandos órfãos de entrarem no histórico (`QUndoStack`) ou no diário de persistência. Na deserialização a partir do diário persistido (em todos os 7 comandos canônicos e 12 comandos legados), o comando SHALL ser 100% passivo e declarativo: SHALL apenas reconstruir o objeto em memória a partir do dicionário serializado sem realizar nenhuma consulta ao `CroquiModel`, sem navegar na árvore, sem validar campos no `DESCRIPTOR`, sem consultar buffers de imagem/anexo, sem gerar `UID`s e sem canonizar `caminho_msg`.

#### Scenario: Tentativa de criação de comando com mensagem desanexada/órfã
- **WHEN** um comando `CmdAlterarCampo`, `CmdAdicionarRepeated`, `CmdRemoverRepeated` ou `CmdMoverRepeated` for instanciado diretamente com uma instância de mensagem Protobuf que não pertence à árvore do `CroquiModel`
- **THEN** o comando SHALL disparar `ValueError` descrevendo que a mensagem alvo é órfã, impedindo a sua execução e gravação no diário

#### Scenario: Criação de comando legítimo na mensagem raiz ou mensagem filha conectada
- **WHEN** um comando for instanciado para alterar um campo da mensagem raiz `Croqui` ou de uma mensagem filha conectada à árvore (via instância viva ou string de `alvo`)
- **THEN** o comando SHALL ser criado com sucesso, validando o campo na mensagem alvo e permitindo execução e serialização normais

#### Scenario: Deserialização de comando com caminho corrompido ou campo inexistente
- **WHEN** o histórico ou diário tentar deserializar um registro cujo dicionário esteja estruturalmente malformado (como classe desconhecida, tipo Protobuf inexistente ou chaves obrigatórias ausentes)
- **THEN** o sistema SHALL descartar o registro com aviso em log e prosseguir com os demais registros sem travar o editor

#### Scenario: Deserialização declarativa a partir do diário
- **WHEN** qualquer comando canônico ou legado for deserializado a partir dos dados gravados em disco e empilhado com carregamento silencioso armado (mesmo quando seu `caminho_msg` referenciar uma entidade removida, migrada ou com outra variante `oneof` na árvore atual)
- **THEN** o comando SHALL ser reconstruído e empilhado sem tocar na árvore ou nos buffers do `CroquiModel`, sem emitir nenhum registro de erro em log, sem atribuir novos `UID`s e mantendo seu `caminho_msg` exatamente idêntico ao persistido

### Requirement: Resolução Tardia de Mensagens Alvo em Comandos Protobuf
Os comandos derivados de `ComandoEditor` que operam sobre mensagens da árvore Protobuf SHALL armazenar e utilizar resolução tardia (*lazy resolution*) através de um identificador de `alvo` em três níveis:
1. **`UID` direto** (ex.: `"esc_1234"`): quando a mensagem possui campo `uid` registrado no `IndiceUidsModel` (ou é a variante ativa de uma `Escalada` com `uid`).
2. **Ancoragem no ancestral mais próximo com `UID` + subcaminho relativo** (ex.: `"setor_abcd.imagens.0"` ou `"esc_1234.via.0.caminho"`): quando a submensagem não possui `uid` próprio, mas descende de uma entidade com `uid`.
3. **Fallback posicional global desde a raiz** (ex.: `"picos.0.imagens.1"` ou `"mapas.0.referencias.2"`): quando nenhum ancestral possui `uid`.

A mensagem alvo viva no modelo SHALL ser resolvida dinamicamente a partir da árvore ativa via `caminho_msg` exclusivamente no momento da execução das operações de `undo()`, `executar_redo()` e `mergeWith()`, atualizando o cache interno para a instância viva atual e recorrendo a `_msg_cache` apenas como fallback caso a navegação não localize o caminho. No momento exato em que a mensagem alvo for resolvida com sucesso durante a execução (`undo()`, `executar_redo()` ou `mergeWith()`), o comando SHALL realizar canonização permanente *lazy* de `caminho_msg` (atualizando um caminho posicional para ancoragem baseada em `UID` caso a mensagem ou um ancestral intermediário possua `uid` na árvore viva naquele instante), mantendo intocados quaisquer comandos da pilha que não tenham sido executados. Componentes visuais de formulário que editam submensagens singulares inline ou wrappers de arquivo (como `WidgetMensagemCoordenada`, `WidgetEditorMarkdown` e `WidgetCampoNomeArquivo`) SHALL manter ou re-resolver a referência da submensagem a partir do caminho canônico no modelo ativo sempre que a submensagem ou seus ancestrais forem podados e recriados por `ClearField`. Caso a mensagem alvo não exista, esteja fora dos limites de repetição ou inacessível no momento da execução, o sistema SHALL tratar a falha através da exceção tipada `MensagemAlvoNaoEncontradaError(LookupError)` ou retorno `None` seguro, abortando a operação sem corromper a árvore.

#### Scenario: Execução de undo com mensagem alvo existente via caminho
- **WHEN** o usuário aciona Desfazer (Undo) em um comando deserializado ou executado previamente cujo `alvo` (`caminho_msg`) é um `UID` (`"esc_1234"`), um subcaminho ancorado em `UID` (`"esc_1234.via.0"`) ou um caminho posicional desde a raiz (`"picos.0"`)
- **THEN** o comando consulta o `IndiceUidsModel` em $O(1)$ (quando ancorado em `UID`) ou navega a partir da raiz `Croqui` pelo `caminho_msg`, localiza a instância viva correspondente e aplica a reversão com sucesso

#### Scenario: Canonização permanente lazy de caminho posicional na hora da execução
- **WHEN** um comando foi criado ou deserializado com um `caminho_msg` posicional sem `UID` (ex.: `"picos.0.setores_ou_grupos.0.setor.conteudo.escaladas.0.via_esportiva"`)
- **THEN** enquanto `undo()` ou `redo()` não for invocado nele, `caminho_msg` permanece inalterado; e no momento em que `undo()` ou `executar_redo()` resolver a entidade viva e ela (ou um ancestral) possuir `uid`, `caminho_msg` passa a armazenar permanentemente o identificador canônico ancorado nesse `uid`

#### Scenario: Re-resolução de submensagem viva após limpeza no objeto pai
- **WHEN** uma submensagem singular opcional (ex.: `localizacao_estacionamento`, `SecaoPaginas.conteudo` ou `PaginasCroqui.regras`) é limpa no pai via `ClearField` durante um `Undo` e em seguida o usuário executa `Redo` ou edita novamente os campos da submensagem no formulário em cache
- **THEN** tanto o comando na `QUndoStack` quanto os widgets no formulário (`WidgetMensagemCoordenada`, `WidgetEditorMarkdown` e `WidgetCampoNomeArquivo`) resolvem e operam sobre a nova instância viva da submensagem anexada ao pai, atualizando seus identificadores reativos e exibição visual sem mutar referências órfãs e sem lançar `ValueError`

#### Scenario: Execução de undo com mensagem alvo inexistente ou índice fora de limite
- **WHEN** o usuário aciona Desfazer (Undo) e a mensagem alvo não pode ser resolvida pelo `alvo` (por exemplo, `UID` inexistente, nó excluído ou índice fora dos limites)
- **THEN** o comando SHALL registrar uma mensagem de erro explícita em log reportando a falha de reversão do alvo e não aplicar mutações inconsistentes no modelo

#### Scenario: Navegação segura com tratamento de limites e oneofs inativos
- **WHEN** o sistema navega pela árvore do modelo através de um caminho contendo índices de lista ou seleções de `oneof`
- **THEN** o navegador SHALL verificar os limites de repetição da lista antes de indexar e verificar se a variante do `oneof` está ativa, retornando `None` de forma segura caso o caminho seja inválido em vez de disparar exceções não tratadas

#### Scenario: Despacho de sinal ignora comando com mensagem alvo nula ou não resolvida
- **WHEN** o sistema processa um comando cuja mensagem alvo não pôde ser resolvida no modelo
- **THEN** nenhuma emissão de sinais reativos inconsistentes com identificador nulo SHALL ocorrer

### Requirement: Comandos Compostos Serializáveis (CmdMacro)
O sistema SHALL fornecer a classe `CmdMacro` para agrupar sequências ordenadas de comandos filhos derivados de `ComandoEditor`. O `CmdMacro` SHALL executar os comandos filhos em ordem no `executar_redo()`, em ordem reversa no `undo()`, e propagar `armar_carregamento_silencioso()` para todos os filhos. O `CmdMacro` SHALL implementar métodos `serializar()` e `deserializar()` completos para integração transparente com o `GerenciadorDiario` (`diario_pendente.bin` e `diario_salvo.bin`).

#### Scenario: Execução e reversão de macro
- **WHEN** um `CmdMacro` contendo múltiplos comandos filhos for executado na `QUndoStack`
- **THEN** todos os subcomandos SHALL ser aplicados em ordem no modelo
- **WHEN** o usuário aciona Desfazer (Undo)
- **THEN** todos os subcomandos SHALL ser revertidos em ordem inversa de forma atômica em um único passo da pilha

#### Scenario: Serialização e restauração do diário
- **WHEN** um `CmdMacro` for gravado no `diario_pendente.bin` e posteriormente restaurado via `deserializar_comando`
- **THEN** todos os subcomandos SHALL ser perfeitamente reconstruídos com suas classes e parâmetros originais sem perda de dados

### Requirement: Proibição Arquitetural de Macros Nativos do Qt
O sistema SHALL proibir qualquer chamada direta aos métodos `beginMacro` ou `endMacro` do `QUndoStack` do PySide6 em todo o código-fonte do editor, prevenindo o descarte silencioso de operações pelo diário de persistência. Essa restrição SHALL ser validada de forma automatizada pela suíte de testes de arquitetura.

#### Scenario: Detecção de uso indevido de beginMacro/endMacro
- **WHEN** a suíte de testes de arquitetura (`arquitetura_mvc_test.py`) analisar o código do editor via AST
- **THEN** nenhuma invocação a `beginMacro` ou `endMacro` SHALL ser encontrada
- **WHEN** algum arquivo introduzir chamada a `beginMacro` ou `endMacro`
- **THEN** o teste de arquitetura SHALL falhar imediatamente com mensagem explicativa instruindo o uso de `CmdMacro`

### Requirement: Comandos Atômicos de Buffers em Memória (CmdAlterarImagem e CmdAlterarAnexo)
O sistema SHALL prover `CmdAlterarImagem` e `CmdAlterarAnexo` em `editor/commands/comandos_protobuf.py` capturando `bytes_antigos` automaticamente (de RAM ou disco). O `CroquiModel` SHALL manter *tombstones* em `_imagens_removidas` (ocultando imagens removidas imediatamente e aplicando `unlink` seguro na subpasta `imagens/` no salvamento, emitindo `croqui_salvo`), permitindo restauração integral via `Undo` antes e depois de salvar, com anonimização das chaves plurais no diário e inclusão de `_imagens_removidas` no oráculo de simetria.

#### Scenario: Adição e reversão de imagem no buffer em memória via CmdAlterarImagem
- **WHEN** `CmdAlterarImagem` for executado para registrar uma nova imagem `"foto.webp"` que ainda não existia no `CroquiModel`
- **THEN** o comando captura `bytes_antigos=None`, armazena os novos bytes no buffer `_imagens_em_memoria` e faz o `CroquiModel` emitir `imagem_alterada("foto.webp")`
- **WHEN** o usuário aciona Desfazer (Undo)
- **THEN** o comando remove `"foto.webp"` do buffer `_imagens_em_memoria` e faz o `CroquiModel` emitir `imagem_alterada("foto.webp")`

#### Scenario: Remoção de imagem existente em disco com persistência e restauração via Undo pós-salvamento
- **WHEN** `CmdAlterarImagem` é executado com `bytes_novos=None` para uma imagem `"imagens/antiga.webp"` previamente salva em disco
- **THEN** o comando retém os bytes originais em `bytes_antigos`, marca `"imagens/antiga.webp"` em `_imagens_removidas` (fazendo `obter_bytes_imagem` retornar `None` e emitindo `imagem_alterada`) e, ao salvar o croqui, remove o arquivo `"imagens/antiga.webp"` do disco
- **WHEN** o usuário aciona Desfazer (`Undo`) após o salvamento
- **THEN** `CmdAlterarImagem.undo()` reinjeta os `bytes_antigos` originais no `CroquiModel`, remove o *tombstone* e permite que o próximo salvamento recrie o arquivo `"imagens/antiga.webp"` intacto no disco.

#### Scenario: Substituição e reversão de anexo no buffer em memória via CmdAlterarAnexo
- **WHEN** `CmdAlterarAnexo` for executado para substituir os bytes de `"guia.pdf"` no `CroquiModel`
- **THEN** o comando retém os bytes anteriores de `"guia.pdf"` e grava os novos bytes em `_anexos_em_memoria`
- **WHEN** o usuário aciona Desfazer (Undo)
- **THEN** os bytes originais de `"guia.pdf"` são integralmente restaurados em `_anexos_em_memoria`

### Requirement: Operações de Alto Nível via Composição em CmdMacro
As operações compostas nos Controllers (`CroquiController` e `MapasController`) e no servidor MCP SHALL compor `CmdMacro` exclusivamente com os 6 comandos folha canônicos. Em `alterar_campo_imagem` e `substituir_imagem_mapa`, quando a imagem anterior (em RAM ou disco) ficar sem referências em mapas, thumbnails, capa ou textos Markdown, o Controller SHALL empilhar sua remoção reversível via `CmdAlterarImagem(bytes_novos=None, bytes_antigos=...)` no mesmo `CmdMacro`.

#### Scenario: Migração de setor executada e desfeita como CmdMacro atômico
- **WHEN** o usuário ou ferramenta MCP invoca a migração de um setor de um pico de origem para um pico de destino
- **THEN** o Controller constrói e empilha um `CmdMacro` contendo a remoção do setor da lista de origem, a inserção no destino e os ajustes de campos de referências/escaladas necessários
- **WHEN** o usuário aciona Desfazer (Undo)
- **THEN** todos os passos do `CmdMacro` são revertidos na ordem inversa em uma única transição atômica, restaurando o setor ao pico e índice originais com seu `UID` intacto

#### Scenario: Alteração de campo de imagem com limpeza de imagem órfã via CmdMacro
- **WHEN** o usuário ou ferramenta MCP substitui a imagem de um objeto (`imagens/antiga.webp` -> `imagens/nova.webp`) e a imagem anterior (em RAM ou disco) não é referenciada por mais nenhum mapa, thumbnail, capa ou texto Markdown do croqui
- **THEN** o Controller empilha um `CmdMacro` combinando a adição da nova imagem (`CmdAlterarImagem`), a atualização do campo (`CmdAlterarCampo`) e a remoção reversível da imagem órfã anterior (`CmdAlterarImagem` com `bytes_novos=None` e `bytes_antigos` preservados), marcando-a em `_imagens_removidas` para remoção no disco ao salvar
- **WHEN** o usuário aciona Desfazer (Undo) (antes ou depois de salvar)
- **THEN** a imagem anterior é restaurada integralmente na memória RAM, o campo volta ao valor antigo e a nova imagem é marcada como removida

#### Scenario: Preservação de imagem anterior quando ainda referenciada em Markdown ou outro mapa
- **WHEN** a imagem anterior `imagens/compartilhada.webp` é substituída em um mapa mas continua referenciada em outro mapa ou em um campo Markdown (`![Foto](imagens/compartilhada.webp)`)
- **THEN** o Controller não empilha remoção de `imagens/compartilhada.webp`, mantendo o arquivo intacto em RAM e no disco.

### Requirement: Isolamento de Comandos Legados para Retrocompatibilidade de Diários
As 12 classes de comando descontinuadas (`CmdAlterarPrimitivo`, `CmdRenomearEscalada`, `CmdAlterarOneof`, `CmdAlterarRepeatedItem`, `CmdAlterarMultiplosRepeatedItems`, `CmdAlterarMetadadosCaminhoNovo`, `CmdAlterarCampoImagem`, `CmdInserirImagemMarkdown`, `CmdInserirBotaoMarkdown`, `CmdAdicionarMapaArquivo`, `CmdSubstituirImagemMemoria`, `CmdMigrarSetor`) SHALL ser isoladas no módulo `editor/commands/comandos_legados.py` e mantidas registradas no despachante `deserializar_comando`. Nenhum código novo de produção ou ferramenta MCP SHALL instanciar essas classes.

#### Scenario: Restauração de diário local contendo comandos legados
- **WHEN** o editor abrir um croqui que possua `diario_pendente.bin` ou `diario_salvo.bin` gravado com qualquer uma das 12 classes de comando legadas
- **THEN** `deserializar_comando` reconstrói a instância correspondente a partir de `editor/commands/comandos_legados.py` e permite ao usuário executar Desfazer (Undo) e Refazer (Redo) normalmente sem perda de histórico

### Requirement: Geração Automática e Determinística de UIDs em Comandos de Adição e Substituição
Os comandos canônicos que introduzem ou substituem mensagens Protobuf na árvore do croqui (`CmdAdicionarRepeated` e `CmdAlterarCampo` nas modalidades de item de lista, `oneof` e submensagem) SHALL garantir automaticamente, exclusivamente na instanciação ao vivo de novos comandos, que toda mensagem ou submensagem com campo `uid` vazio na subárvore recebida receba um NanoID de 14 caracteres antes do congelamento do estado, preservando identificadores pré-existentes em `Undo`, `Redo` e deserialização. Durante a deserialização a partir do diário, nenhum `UID` novo SHALL ser gerado: comandos gravados sem `UID` permanecem sem `UID` enquanto não forem executados.

#### Scenario: Adição de entidade sem UID em lista repeated gera NanoID imediatamente
- **WHEN** `CmdAdicionarRepeated` é instanciado ao vivo e executado com uma mensagem `Escalada`, `Botao`, `PontoDeInteresse`, `SetorOuGrupo` ou `ArquivoSetor` cujo campo `uid` (direto ou em `.conteudo`) está vazio
- **THEN** o comando atribui imediatamente um `uid` NanoID de 14 caracteres à mensagem (e a quaisquer submensagens com `uid` vazio em sua subárvore), congela esse `uid` em `self.valor` e insere a entidade no `CroquiModel`, tornando-a instantaneamente indexada no `IndiceUidsModel`

#### Scenario: Preservação do mesmo UID após ciclos de Undo e Redo
- **WHEN** uma entidade recém-adicionada via `CmdAdicionarRepeated` recebe um `uid` automático, a ação é desfeita (`undo`) e em seguida refeita (`redo`)
- **THEN** a entidade reinserida no `CroquiModel` preserva exatamente o mesmo `uid` gerado na instanciação inicial do comando, mantendo válidas quaisquer referências que apontem para ela

#### Scenario: Preservação de UID pré-existente na instanciação e deserialização
- **WHEN** `CmdAdicionarRepeated` ou `CmdAlterarCampo` é instanciado ou deserializado do diário com uma mensagem que já possui o campo `uid` preenchido
- **THEN** o comando preserva inalterado o `uid` original sem sobrescrevê-lo

#### Scenario: Preservação de ausência de UID na deserialização de comando legado
- **WHEN** `CmdAdicionarRepeated` ou `CmdAlterarCampo` é deserializado do diário com uma mensagem gravada sem `uid` preenchido
- **THEN** o comando preserva o `uid` vazio sem inventar `uid` novo enquanto não houver nova instanciação ao vivo

#### Scenario: Alteração de variante oneof ou submensagem gera UID quando vazio
- **WHEN** `CmdAlterarCampo` é instanciado ao vivo para definir ou substituir uma variante de `oneof`, submensagem singular ou item de lista `repeated` cuja nova mensagem possui campo `uid` vazio
- **THEN** o comando preenche automaticamente o `uid` na nova mensagem antes de congelar `valor_novo` e aplica a mutação indexando o novo `uid` no `IndiceUidsModel`

### Requirement: Migração de Escalada e Alteração Multi-Alvo em Lote via CmdMacro
O `CroquiController` SHALL disponibilizar os métodos compostos `migrar_escalada` (combinando `CmdRemoverRepeated` no setor de origem e `CmdAdicionarRepeated` no setor de destino sem expurgar imagens da escalada em RAM) e `alterar_em_lote` (instanciando e validando previamente todos os comandos de múltiplos alvos antes de empilhar um único `CmdMacro` na `QUndoStack`). Ao construir subcomandos múltiplos para um mesmo alvo em `_construir_comandos_para_alvo`, `adicionar_multiplos_repeated` e `alterar_multiplos_repeated_items`, o controller SHALL resolver e validar o caminho canônico `caminho_res` uma única vez e repassar a string `alvo=caminho_res` aos comandos folha sem repetir varreduras DFS $O(\text{Croqui})$ na árvore. O `CroquiModel` SHALL reconstruir `IndiceUidsModel` em operações `repeated` (`_adicionar_repeated`, `_remover_repeated`, `_mover_repeated`, `_alterar_repeated_item`) exclusivamente quando `campo_nome` pertencer ao conjunto de coleções com UIDs indexados (`botoes`, `picos`, `setores_ou_grupos`, `setores`, `escaladas`, `enfiadas`), evitando reconstruções repetitivas em coleções de curadoria ou anexos auxiliares.

#### Scenario: Migração de escalada preserva imagens em RAM e reverte em um único Undo
- **WHEN** `CroquiController.migrar_escalada` move uma `Escalada` contendo imagens associadas de um `Setor` de origem para um `Setor` de destino
- **THEN** as imagens em memória RAM da escalada são preservadas durante o `redo()`, o `uid` da escalada permanece inalterado no setor de destino, e um único `undo()` restaura a escalada ao setor e índice originais

#### Scenario: Alteração em lote multi-alvo valida todos os comandos antes de empilhar CmdMacro
- **WHEN** `CroquiController.alterar_em_lote` recebe uma sequência de operações para diferentes alvos da árvore Protobuf
- **THEN** todos os comandos folha (`CmdAlterarCampo`, `CmdRemoverRepeated`, `CmdAdicionarRepeated`) são instanciados e validados antes de empilhar um único `CmdMacro` na `QUndoStack`, garantindo reversão integral em um passo de `undo()`

#### Scenario: Alteração em lote sobre coleções de curadoria executa em tempo sub-segundo sem reindexar UIDs
- **WHEN** `CroquiController.alterar_em_lote` substitui dezenas de listas `betas_nao_scorados` e `betas_nao_revisados` em um croqui populado com milhares de `betas_rejeitados`
- **THEN** o controller reutiliza o caminho canônico em $O(1)$ nos subcomandos gerados, o `CroquiModel` não dispara reconstrução do `IndiceUidsModel` nem emite `indice_alterado`, e o lote completo conclui em menos de `200 ms` com reversão atômica por um único `undo()`

### Requirement: Sugestão de Campos Válidos em Erros de Campo Inexistente e Preservação Opt-In em Oneof
Quando um comando Protobuf ou validação de alvo receber um nome de campo inexistente na mensagem alvo, a exceção `ValueError` SHALL listar em ordem alfabética os nomes de campos e `oneofs` válidos do `DESCRIPTOR` daquela mensagem. Adicionalmente, `CroquiController.alterar_campo` e `alterar_em_lote` SHALL suportar `preservar_campos_compativeis: bool = False` na troca de ramo `oneof`, e `MapasController.remover_referencia` SHALL remover referências via comandos na `QUndoStack`.

#### Scenario: Mensagem de ValueError lista campos válidos quando campo não existe no DESCRIPTOR
- **WHEN** `CmdAlterarCampo` ou `validar_pertence_ao_croqui` é invocado com um `campo_nome` inexistente na mensagem alvo (ex.: `campo_nome="descricao"` em `ColecaoDeMapas`)
- **THEN** o `ValueError` lançado informa o nome da mensagem (`ColecaoDeMapas`) e inclui a lista ordenada dos campos válidos definidos no seu `DESCRIPTOR` (ex.: `mapas`)

#### Scenario: Remoção de referência em MapasController reversível via QUndoStack
- **WHEN** `MapasController.remover_referencia` é chamado para remover um subconjunto de `pontos_uids` ou uma `Referencia` completa de um `Mapa`
- **THEN** a mutação é executada via `CmdAlterarCampo` ou `CmdRemoverRepeated` (agrupados em `CmdMacro` se múltiplas entradas forem afetadas) e um único `undo()` restaura integralmente as referências anteriores

