# Spec Delta

## ADDED Requirements

### Requirement: Sincronia de Limpeza e Recuo Pós-Salvamento em Modos Com e Sem Diário Salvo
O gerenciador de histórico SHALL esvaziar integralmente a pilha de desfazer/refazer antes de carregar o histórico salvo (mesmo com diário salvo vazio) e, em modo somente pendente, SHALL registrar recuos abaixo do ponto salvo de forma auto-contida no diário pendente para reversão fiel na recuperação pós-falha.

#### Scenario: Limpeza da pilha ao carregar diário salvo vazio
- **WHEN** a pilha de histórico contém comandos de uma instância anterior do croqui (inclusive comandos desfeitos no ramo de refazer) e o carregamento do histórico salvo é executado sobre um diário salvo vazio
- **THEN** a pilha de desfazer/refazer SHALL ser esvaziada por completo antes do retorno, impedindo que um Refazer subsequente mute o modelo descartado ou duplique comandos no diário pendente.

#### Scenario: Recuperação de recuo pós-salvamento e novo ramo em modo apenas pendente
- **WHEN** o usuário edita e salva um croqui em modo somente pendente, aciona Desfazer sobre uma ou mais edições recém-salvas, realiza uma nova edição e recupera a sessão após encerramento inesperado
- **THEN** o sistema SHALL reverter no modelo recém-carregado as edições salvas que haviam sido desfeitas e aplicar em seguida as novas edições do ramo ativo, preservando a contagem exata de itens em coleções repetidas sem duplicação nem erro de índice ao acionar Desfazer novamente.

#### Scenario: Retorno ao estado salvo via Refazer em modo apenas pendente esvazia alterações pendentes
- **WHEN** o usuário salva o croqui em modo somente pendente, aciona Desfazer e em seguida aciona Refazer retornando exatamente ao ponto salvo da sessão
- **THEN** o diário pendente SHALL ficar vazio e o sistema NÃO SHALL acusar alterações pendentes na próxima abertura.
