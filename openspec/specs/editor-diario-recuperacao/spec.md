# editor-diario-recuperacao Specification

## Purpose
Garantir a persistência transacional append-only de comandos de edição (`diario_pendente.bin` e `diario_salvo.bin`), a recuperação segura pós-crash, a invalidação pós-migração e o carregamento silencioso sem efeitos colaterais do histórico entre sessões do Editor Aresta.
## Requirements
### Requirement: Gravação Transacional de Comandos em Modo Append-Only
O sistema SHALL persistir cada comando executado na pilha de histórico (`QUndoStack`) no arquivo binário `diario_pendente.bin` localizado na pasta do croqui experimental, utilizando a biblioteca `editor/core/diario.py` e serialização `pickle` em modo append (`"ab"`), com tempo de escrita de baixa latência e desacoplado de mutações no sistema de arquivos do croqui.
- **Eficiência em Comandos Mesclados**: Quando um comando sofrer coalescência/mesclagem no topo da pilha (`mergeWith`), o sistema SHALL sincronizar a alteração pendente sem descartar o cache de comandos anonimizados em memória e sem disparar releitura completa de arquivos de diário em disco ou reprocessamento síncrono de imagens para o contexto de telemetria a cada tecla.

#### Scenario: Execução de comando e persistência imediata
- **WHEN** um `QUndoCommand` é empilhado e executado na `QUndoStack`
- **THEN** os dados serializados do comando (`serializar(anonimizado=False)`) são anexados instantaneamente ao arquivo `diario_pendente.bin`.

#### Scenario: Coalescência de Comandos Mesclados sem Invalidação de Cache
- **WHEN** um comando de alteração de texto contínuo é mesclado no topo da pilha pelo `QUndoStack`
- **THEN** o sistema atualiza o diário pendente sem invalidar o cache de comandos anonimizados e sem reler `diario_salvo.bin` do disco.


### Requirement: Consolidação de Histórico no Salvamento
Ao executar o salvamento e compilação do croqui experimental, o sistema SHALL transferir (fazer append) de todos os comandos contidos em `diario_pendente.bin` para o arquivo `diario_salvo.bin`, e em seguida truncar `diario_pendente.bin` para 0 bytes.

#### Scenario: Salvamento com sucesso
- **WHEN** o usuário aciona o salvamento do croqui e o commit local é finalizado com sucesso
- **THEN** os comandos pendentes são consolidados em `diario_salvo.bin` e `diario_pendente.bin` fica vazio.

### Requirement: Detecção de Encerramento Anômalo e Recuperação de Sessão
Ao carregar um croqui experimental, o sistema SHALL inspecionar o arquivo `diario_pendente.bin`. Se o arquivo possuir tamanho maior que zero, o sistema SHALL exibir o diálogo modal `editor/views/dialogo_recuperacao_sessao.py` informando ao usuário sobre alterações não salvas detectadas da sessão anterior, oferecendo as opções "Recuperar Trabalho" e "Descartar".

#### Scenario: Usuário escolhe recuperar trabalho não salvo
- **WHEN** o usuário seleciona a opção "Recuperar Trabalho" no diálogo de recuperação
- **THEN** o editor carrega os dados consolidados do croqui e executa o replay ordenado de todos os comandos deserializados de `diario_pendente.bin`, populando a `QUndoStack` para que o usuário possa continuar trabalhando ou acionar Desfazer (Undo).

#### Scenario: Usuário escolhe descartar trabalho não salvo
- **WHEN** o usuário seleciona a opção "Descartar" no diálogo de recuperação
- **THEN** o arquivo `diario_pendente.bin` é truncado/deletado e o croqui é aberto em seu estado salvo anterior.

### Requirement: Tolerância a Falhas na Leitura do Diário
O parser de leitura do diário e o carregador do histórico de comandos salvos SHALL ser resiliente a encerramentos abruptos durante a escrita de um registro e a inconsistências estruturais na deserialização de comandos de sessões passadas. O carregador SHALL capturar e ignorar com segurança exceções de busca e índice (`LookupError`, incluindo `MensagemAlvoNaoEncontradaError`, `IndexError` e `KeyError`), bem como `ValueError`, `AttributeError` e `TypeError`, descartando o comando inconsistente com log de aviso e processando todos os demais comandos íntegros até o final do diário. Durante a reconstrução do diário na pilha de desfazer, tanto a deserialização dos comandos quanto o empilhamento com carregamento silencioso SHALL operar sem consultar a árvore atual do modelo e com o despacho de eventos reativos de interface silenciado, garantindo zero emissões de log de erro para passos históricos intermediários.

#### Scenario: Leitura de diário com registro incompleto no fim do arquivo
- **WHEN** o editor lê um `diario_pendente.bin` cujo último comando foi cortado por falta de energia
- **THEN** os comandos íntegros anteriores são restaurados com sucesso e o erro de final de arquivo é tratado sem abortar a inicialização.

#### Scenario: Leitura de diário salvo com comando referenciando índice ausente
- **WHEN** o editor lê um comando em `diario_salvo.bin` cuja deserialização falha com `IndexError`, `MensagemAlvoNaoEncontradaError` ou `LookupError`
- **THEN** o comando inválido é descartado com log de aviso e a inicialização do editor prossegue normalmente carregando os demais comandos válidos sem disparar erro não tratado para telemetria

#### Scenario: Carregamento silencioso de passos intermediários sem erros falsos-positivos
- **WHEN** `carregar_diario_salvo` lê comandos válidos de passos intermediários cujos alvos foram posteriormente movidos para grupos, excluídos ou tiveram sua variante `oneof` alterada antes do salvamento final
- **THEN** todos os comandos são empilhados silenciosamente na `QUndoStack` sem emitir nenhum log de nível `ERROR` e permanecem prontos para reversão ordenada via Desfazer (Undo)

#### Scenario: Silenciamento de sinais reativos durante carregamento silencioso do diário
- **WHEN** `carregar_diario_salvo` empilha múltiplos comandos na `QUndoStack` com carregamento silencioso armado
- **THEN** o gerenciador de histórico suprime a execução de `_despachar_sinal`, impedindo a resolução ansiosa de propriedades de entidade e a emissão de sinais de UI para instâncias nulas ou desatualizadas

### Requirement: Invalidação de Diários após Execução de Migrações
Sempre que o motor de migrações executar ao menos uma migração pendente nos arquivos de um croqui durante sua abertura, o sistema SHALL invalidar e limpar integralmente tanto o histórico consolidado (`diario_salvo.bin`) quanto o histórico pendente (`diario_pendente.bin`) e os respectivos caches em memória antes de inicializar a pilha de desfazer/refazer da sessão.

#### Scenario: Limpeza automática de diários quando migração altera o croqui na abertura
- **WHEN** o usuário abre um croqui experimental que possui `diario_salvo.bin` ou `diario_pendente.bin` de sessões anteriores e `aplicar_migracoes` executa uma ou mais migrações pendentes
- **THEN** ambos os arquivos de diário são limpos/truncados antes do carregamento do histórico, nenhum diálogo de recuperação obsoleto é exibido e a pilha `QUndoStack` inicia limpa e sincronizada com o novo estado migrado

#### Scenario: Preservação de diários quando nenhuma migração é executada
- **WHEN** o usuário abre um croqui experimental já atualizado (`aplicar_migracoes` retorna `False`)
- **THEN** `diario_salvo.bin` e `diario_pendente.bin` são preservados e processados normalmente na abertura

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


