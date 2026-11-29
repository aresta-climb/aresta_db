# Spec Delta

## ADDED Requirements

### Requirement: Coordenação de Janelas em Segundo Plano e Pílulas na Barra Superior
Cada instância de `JanelaPrincipal` SHALL coordenar de forma isolada suas janelas independentes de processamento em segundo plano (como Coleta de Betas e Geração de Mapa de Pontos Rodoviários), garantindo instância única por chave de tarefa dentro daquele croqui, exibindo pílulas clicáveis de status no canto direito da `toolbar_superior` e encerrando cooperativamente todas as janelas e threads filhas ao fechar a `JanelaPrincipal` ou recarregar outro croqui.

#### Scenario: Instância única por tarefa dentro da mesma JanelaPrincipal e isolamento entre croquis
- **WHEN** uma tarefa em segundo plano já possui janela aberta em uma `JanelaPrincipal` e o usuário aciona novamente o ponto de entrada da mesma tarefa naquele croqui
- **THEN** o sistema SHALL restaurar e trazer para frente a janela existente (`showNormal`, `raise_` e `activateWindow`) sem iniciar uma segunda execução concorrente, mantendo independentes eventuais janelas de outros croquis abertos em outras instâncias de `JanelaPrincipal`.

#### Scenario: Atualização em tempo real e foco pela pílula na Barra Superior
- **WHEN** uma janela de tarefa em segundo plano é aberta ou emite progresso na `JanelaPrincipal`
- **THEN** a `toolbar_superior` SHALL exibir à direita uma pílula clicável correspondente atualizando o estado/progresso em tempo real e, ao ser clicada pelo usuário em qualquer aba do editor, SHALL restaurar e trazer a respectiva janela secundária para o primeiro plano.

#### Scenario: Persistência do aviso na pílula após conclusão ou falha até o fechamento da janela
- **WHEN** uma tarefa em segundo plano conclui com sucesso ou falha com erro
- **THEN** a `JanelaPrincipal` SHALL disparar imediatamente um `NotificacaoToast` informativo e manter a pílula visível na `toolbar_superior` no estado concluído ou de alerta até que o usuário feche explicitamente a janela secundária correspondente (pelo botão `"Fechar"` ou pelo botão de fechar da moldura).

#### Scenario: Adiamento seguro de mutações em segundo plano durante salvamento ativo
- **WHEN** um lote ou resultado de tarefa em segundo plano fica pronto enquanto a `JanelaPrincipal` está executando um salvamento assíncrono (`_salvando == True`)
- **THEN** o coordenador SHALL reter a mutação em memória na thread principal e aplicá-la imediatamente após o sinal `salvamento_finalizado`, evitando sobrescrita pelo recarregamento pós-salvamento sem bloquear a interface.

#### Scenario: Encerramento limpo de janelas secundárias ao fechar o croqui
- **WHEN** a `JanelaPrincipal` é fechada ou recarrega outro croqui
- **THEN** o sistema SHALL solicitar cancelamento cooperativo às threads em segundo plano vinculadas àquela janela, aguardar seu término limitado e fechar suas janelas secundárias top-level para não manter o processo ativo indevidamente.

## MODIFIED Requirements

### Requirement: Contexto Dinâmico da Toolbar Superior
As páginas exibidas na área central SHALL ter a capacidade de adicionar e remover botões específicos de seu contexto na Toolbar Superior antes do espaçador de alinhamento direito, preservando as pílulas de tarefas em segundo plano ancoradas na extrema direita.

#### Scenario: Mudança de contexto limpa botões específicos
- **WHEN** o usuário troca de uma página que adicionou botões para uma página padrão
- **THEN** os botões específicos da página anterior SHALL ser removidos da Toolbar Superior

#### Scenario: Ações contextuais não deslocam pílulas de segundo plano da extrema direita
- **WHEN** uma página adiciona ações contextuais na Toolbar Superior enquanto existem pílulas de tarefas em segundo plano visíveis
- **THEN** as ações contextuais SHALL ser inseridas à esquerda do espaçador expansível direito e as pílulas de tarefas em segundo plano SHALL permanecer fixas na extrema direita da barra.
