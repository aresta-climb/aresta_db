# Spec Delta

## ADDED Requirements

### Requirement: Exigência Fail-Fast de Sessão Autenticada na Submissão
A `TarefaPublicacao` e o `PublishController` MUST exigir uma `SessaoUsuario` autenticada válida com JWT antes de iniciar qualquer operação de commit, push ou abertura de Pull Request, sendo proibido sintetizar sessão anônima de fallback.

#### Scenario: Falha explícita ao tentar publicar sem sessão autenticada
- **WHEN** `TarefaPublicacao` ou o fluxo de publicação (via GUI ou MCP) é acionado sem sessão válida retornada pelo `GerenciadorSessao`
- **THEN** o sistema falha imediatamente reportando erro claro de autenticação necessária, sem criar usuário anônimo fictício e sem disparar push para o Git Proxy

## MODIFIED Requirements

### Requirement: Validações Pré-Envio e Resumo na Interface
O editor MUST validar a consistência técnica das alterações antes de disparar operações de rede e apresentar um resumo claro dos arquivos afetados no diálogo de publicação, oferecendo também entrada programática não-bloqueante para o servidor MCP que reutiliza o mesmo fluxo visual de progresso e diálogo final não-modal.

#### Scenario: Bloqueio de Envio com Erros de Compilação
- **WHEN** o croqui experimental contiver erros de compilação ou validação no `croqui.yaml` e o usuário acionar o envio de proposta
- **THEN** o sistema MUST solicitar confirmação explícita do usuário para enviar a proposta com erros para revisão colaborativa; caso cancelado, o envio é bloqueado, mas caso confirmado, o fluxo prossegue

#### Scenario: Detecção de Ausência de Modificações
- **WHEN** o estado do croqui experimental for idêntico à versão `origin/main`
- **THEN** o sistema MUST informar que não há alterações a serem enviadas e encerrar o fluxo sem realizar push

#### Scenario: Resumo de Arquivos no Diálogo de Envio
- **WHEN** o diálogo de submissão for exibido
- **THEN** o diálogo MUST apresentar a contagem e a lista de arquivos a serem enviados (ex: `croqui.yaml` e imagens adicionadas/modificadas)

#### Scenario: Exibição não-modal do diálogo de sucesso no acionamento via MCP
- **WHEN** uma Pull Request é criada ou atualizada com sucesso a partir do acionamento programático do MCP no `PublishController`
- **THEN** o editor MUST exibir `DialogoSucessoPR` em modo não-modal (`show()`) mantendo a janela responsiva e liberando imediatamente o retorno para o chamador MCP
