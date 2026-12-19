## MODIFIED Requirements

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
