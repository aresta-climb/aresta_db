# Spec Delta

## ADDED Requirements

### Requirement: Isolamento do Histórico Global ao Recarregar Croqui
Ao carregar ou recarregar um croqui na Janela Principal substituindo a instância ativa do modelo de dados, o sistema SHALL limpar incondicionalmente a pilha global de desfazer/refazer mesmo quando o workspace ativo não fornecer um gerenciador de diário transacional.

#### Scenario: Limpeza de comandos órfãos ao recarregar croqui sem diário associado
- **WHEN** o usuário realiza edições em um croqui aberto em um workspace sem gerenciador de diário (`None`) e um novo carregamento de croqui é executado na mesma Janela Principal
- **THEN** a pilha global de histórico SHALL ser limpa e zerada, garantindo que nenhum comando referenciando a instância anterior do modelo permaneça disponível para Desfazer ou Refazer.
