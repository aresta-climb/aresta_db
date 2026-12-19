## MODIFIED Requirements

### Requirement: Sincronização Reativa Global do Editor de Imagens
O `WidgetEditorImagens` SHALL sincronizar automaticamente a lista lateral, o cache `self.states`, o visualizador e o botão `"Abrir no Editor de Mapas"` diante de qualquer adição, alteração, substituição ou remoção de imagem (via UI, MCP, *tombstones*, `Undo`/`Redo` ou disco), limpando o visualizador sem erro caso a imagem ativa deixe de existir e executando refresh leve ao entrar na aba ou após `croqui_salvo`.

#### Scenario: Atualização Automática ao Alterar Imagem no Editor de Mapas
- **WHEN** uma imagem for substituída no Editor de Mapas, no formulário de dados ou via MCP (mesmo quando já estiver em cache em `self.states` e não estiver selecionada no momento)
- **THEN** o Editor de Imagens SHALL detectar o sinal `imagem_alterada`, invalidar o cache correspondente em `self.states` e recarregar a visualização da imagem a partir do `CroquiModel` imediatamente (se for a ativa) ou na próxima seleção.

#### Scenario: Remoção Reativa de Imagem Substituída ou Excluída sem Erro de Arquivo Inexistente
- **WHEN** uma imagem listada no `WidgetEditorImagens` for removida da memória ou marcada como removida (*tombstone*) por substituição de mapa, exclusão ou `Undo`
- **THEN** o `WidgetEditorImagens` SHALL reconstruir a lista removendo o item imediatamente, purgar seu estado de `self.states` e, caso fosse a imagem atualmente aberta, selecionar a próxima imagem válida disponível ou limpar o visualizador sem tentar abrir o arquivo removido e sem exibir `FileNotFoundError`.

#### Scenario: Sincronização Leve ao Retornar à Aba Imagens e Atualização do Vínculo com Mapas
- **WHEN** o usuário retorna à aba Imagens após alterações no disco ou após `aresta_salvar` via MCP, ou quando um mapa passa a apontar para outra imagem
- **THEN** o `WidgetEditorImagens` SHALL sincronizar a lista com o estado atual de disco, RAM e *tombstones* e atualizar o estado habilitado do botão `"Abrir no Editor de Mapas"`.
