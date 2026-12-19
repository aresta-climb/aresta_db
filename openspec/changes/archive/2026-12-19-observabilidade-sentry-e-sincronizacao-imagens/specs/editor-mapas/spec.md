## MODIFIED Requirements

### Requirement: Sincronização Reativa Global do Mapa
O sistema SHALL sincronizar automaticamente a cena e a imagem de fundo do mapa ativo sempre que os bytes da imagem, `caminho_imagem_mapa`, dimensões (`largura_mapa`/`altura_mapa`) ou o estado persistido (`croqui_salvo`) mudarem via UI ou MCP, sem exigir troca manual de seleção na lista.

#### Scenario: Atualização Automática ao Alterar Imagem no Editor de Imagens
- **WHEN** a imagem do mapa atual for substituída ou modificada no Editor de Imagens mantendo o mesmo caminho de arquivo
- **THEN** o Editor de Mapas SHALL detectar o sinal `imagem_alterada` e recarregar a nova imagem de fundo da memória RAM sem desalinhar os POIs existentes.

#### Scenario: Atualização Automática ao Trocar caminho_imagem_mapa para Novo Arquivo via MCP ou Dados
- **WHEN** um mapa está aberto no `WidgetEditorMapas` e o campo `caminho_imagem_mapa` (e opcionalmente os bytes da nova imagem) é alterado para um novo nome de arquivo via MCP (`aresta_alterar_campo_imagem` ou `aresta_alterar_campo`) ou via `CmdMacro`
- **THEN** o `WidgetEditorMapas` SHALL atualizar o rótulo na lista lateral e re-renderizar imediatamente a cena ativa com a nova imagem de fundo sem exigir troca manual de seleção.

#### Scenario: Sincronização Após Salvamento via MCP
- **WHEN** o salvamento do croqui é concluído via `aresta_salvar` no MCP (emitindo `croqui_salvo` no `CroquiModel`)
- **THEN** o `WidgetEditorMapas` SHALL ressincronizar o mapa ativo caso sua imagem ou estado persistido tenham sido atualizados.
