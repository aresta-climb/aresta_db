# Spec Delta

## MODIFIED Requirements

### Requirement: Geração e indicador de mapa de pontos de estrada na localização do Pico
Exclusivamente ao editar o campo `localizacao` de uma mensagem `Pico`, o componente `WidgetMensagemCoordenada` SHALL exibir um botão `Gerar Mapa de Pontos` e um indicador de status que alerta com warning quando a malha rodoviária não estiver gerada para a coordenada atual, executando a geração em background (`QThread`) em uma janela independente não-modal de progresso (`DialogoProgressoMalhaEstrada`) desacoplada do ciclo de vida do widget do formulário, contendo faixa de vínculo com o croqui/pico, barra de progresso, log das etapas em tempo real e botões `Cancelar` / `Fechar`, gravando `pico.malha_estrada.conteudo` automaticamente via comando do controlador ao concluir com sucesso.

#### Scenario: Exibição de warning quando o mapa de pontos não foi gerado ou está defasado
- **WHEN** o formulário renderiza `Pico.localizacao` com coordenadas válidas e `pico.malha_estrada.conteudo` está vazia ou possui coordenadas de referência diferentes da localização atual
- **THEN** o widget exibe o botão `Gerar Mapa de Pontos` e o aviso visual de que o mapa de pontos de estrada não foi gerado para aquela localização.

#### Scenario: Geração do mapa de pontos ao clicar no botão ou editar coordenada do Pico
- **WHEN** o usuário clica em `Gerar Mapa de Pontos` (ou confirma a edição/colagem de coordenadas válidas em `Pico.localizacao` quando configurado com cliente automático) com acesso à Overpass API
- **THEN** o Editor abre (ou traz para frente, se já houver geração aberta para aquele `Pico`) a janela top-level não-modal de progresso exibindo o percentual e o log de cada etapa em segundo plano sem bloquear a `JanelaPrincipal` e, ao atingir `100%`, grava imediatamente `pico.malha_estrada.conteudo` via comando do controlador (suportando Undo/Redo), dispara `NotificacaoToast` na `JanelaPrincipal`, atualiza o indicador para o estado gerado e habilita o botão `Fechar` na janela secundária.

#### Scenario: Navegação livre na árvore durante a geração em segundo plano
- **WHEN** a geração do mapa de pontos de um `Pico` está em andamento e o usuário seleciona outro nó na árvore de `Dados` (destruindo o `WidgetMensagemCoordenada` original) ou alterna para outra aba do Editor
- **THEN** a janela de progresso e a `QThread` continuam executando normalmente até concluir e gravar `pico.malha_estrada` no `Pico` alvo sem interromper a tarefa.

#### Scenario: Aborto com erro explícito quando o Pico é removido ou muda de coordenada durante a geração
- **WHEN** a consulta à Overpass API termina em segundo plano, mas o `Pico` alvo foi removido do croqui ou teve `pico.localizacao` alterada para coordenadas diferentes daquelas que iniciaram a geração
- **THEN** o sistema NÃO grava `pico.malha_estrada`, registra mensagem de erro explícita na janela de progresso orientando a tentar novamente, atualiza a pílula da barra superior para estado de alerta e exibe `NotificacaoToast` na `JanelaPrincipal`.

#### Scenario: Cancelamento pelo usuário durante a geração do mapa de pontos
- **WHEN** a janela de progresso está aberta em execução e o usuário clica no botão `Cancelar` (ou fecha a janela confirmando o cancelamento)
- **THEN** o worker em background é interrompido cooperativamente, a janela de progresso é fechada sem alterar `pico.malha_estrada` e o Editor permanece responsivo.

#### Scenario: Falha de conexão ao tentar gerar o mapa de pontos no Editor
- **WHEN** a consulta à Overpass API falha por ausência de internet ou erro dos espelhos durante a geração em background
- **THEN** o Editor preserva a edição das coordenadas sem bloquear o usuário, exibe o erro na janela de progresso com botão `Fechar` e `NotificacaoToast` de alerta, e mantém visível o warning e o botão `Gerar Mapa de Pontos` para nova tentativa.

#### Scenario: Omissão do botão e do warning em coordenadas que não pertencem a Pico
- **WHEN** `WidgetMensagemCoordenada` é instanciado para coordenadas de `Setor`, `Grupo` ou `PontoDeInteresse`
- **THEN** o botão `Gerar Mapa de Pontos` e o indicador de status da malha rodoviária não são exibidos.
