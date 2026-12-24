## MODIFIED Requirements

### Requirement: Motor de Migração Sequencial
O sistema SHALL disponibilizar um motor de migração offline que identifica, ordena e executa scripts sequenciais em croquis desatualizados. Em aplicativos congelados, a busca de scripts SHALL restringir-se ao diretório `migracoes/` embutido no pacote, sem consultar `base_repo/migracoes/`. O módulo SHALL expor funções puras para consultar a maior migração de um diretório, de uma árvore Git ou de um croqui.

#### Scenario: Execução de migrações pendentes
- **WHEN** um croqui com `ultima_migracao` antiga é processado
- **THEN** o motor SHALL executar sequencialmente todos os scripts da pasta `/migracoes/` cujos números de versão sejam superiores à `ultima_migracao` registrada no croqui
- **AND** o motor SHALL atualizar o valor de `ultima_migracao` em `croqui.yaml` para o número do último script executado com sucesso

#### Scenario: Ignorar migrações já aplicadas
- **WHEN** todos os scripts em `/migracoes/` têm números menores ou iguais à `ultima_migracao` registrada no croqui
- **THEN** o motor SHALL ignorar a execução desses scripts e prosseguir com o fluxo normal

#### Scenario: Resolução de scripts em ambiente empacotado
- **WHEN** o motor de migração ou a consulta de versão máxima for invocada dentro de um aplicativo empacotado (`sys.frozen == True`)
- **THEN** o sistema SHALL localizar estritamente os scripts embutidos no pacote (`Contents/Resources/migracoes` no macOS ou `sys._MEIPASS/migracoes`) sem jamais consultar o diretório `base_repo/migracoes/` sincronizado em disco
- **AND** SHALL lançar `FileNotFoundError` explícito caso o diretório embutido não exista no pacote

## ADDED Requirements

### Requirement: Bloqueio Fail-Fast ao Carregar Schema Futuro
O carregador de croquis (`carregar_pacote_croqui`) e o importador de croquis oficiais (`criar_croqui_a_partir_de_oficial`) SHALL validar que `ultima_migracao` do croqui é menor ou igual à versão máxima de migração suportada pelo aplicativo antes de criar pastas, executar migrações ou hidratar o Protobuf com `ParseDict(..., ignore_unknown_fields=True)`. Caso `versao_croqui > versao_editor`, o sistema SHALL lançar `ErroSchemaIncompativel` contendo `versao_croqui` e `versao_suportada`.

#### Scenario: Bloqueio de abertura de croqui com schema mais recente que o editor
- **WHEN** `carregar_pacote_croqui` ou `criar_croqui_a_partir_de_oficial` tenta processar um croqui cujo `croqui.yaml` declara `ultima_migracao` superior à versão máxima embutida no editor (incluindo se a versão embutida for `0`)
- **THEN** o sistema SHALL lançar `ErroSchemaIncompativel` imediatamente sem criar diretórios temporários, sem modificar arquivos em disco e sem invocar `ParseDict`
- **AND** a interface SHALL exibir mensagem clara em português orientando atualizar o Aresta Editor

#### Scenario: Telemetria diferenciada entre Modo Local e ExperimentalWorkspace
- **WHEN** `ErroSchemaIncompativel` ocorrer durante o carregamento em Modo Local (`TarefaInicializacao` com `caminho_croqui_local`)
- **THEN** o editor SHALL apresentar o erro ao usuário sem reportá-lo como bug fatal ao Sentry
- **WHEN** `ErroSchemaIncompativel` ocorrer inesperadamente em um rascunho de `ExperimentalWorkspace` (`TarefaCarregamentoCroqui`)
- **THEN** o editor SHALL reportar o evento ao Sentry na etapa `schema_incompativel_experimental` e informar a necessidade de atualização do aplicativo

### Requirement: Etiquetagem Automática de Marcos de Schema (`schema-v{N}`)
O repositório SHALL disponibilizar a biblioteca `scripts/etiquetar_schema_lib.py` e o workflow `.github/workflows/etiquetar-schema-migracao.yml` acionado em `push` na branch `main` (quando `migracoes/**` mudar) ou via `workflow_dispatch`, criando automaticamente a tag anotada `schema-v{versao_anterior}` apontando para o commit anterior ao push (`github.event.before`, ou `HEAD^1` em disparo manual) sempre que a maior migração da `main` aumentar.

#### Scenario: Push eleva a maior versão de migração na main (único ou múltiplos commits)
- **WHEN** um push na `main` eleva a maior migração em `migracoes/` de `N` (`N > 0`) na referência anterior (`github.event.before` ou `HEAD^1`) para `M` (`M > N`) em `HEAD` e a tag `schema-v{N}` ainda não existe local nem remotamente
- **THEN** o utilitário SHALL criar a tag anotada `schema-v{N}` apontando para o commit anterior ao avanço de schema e realizar push dessa tag para `origin`

#### Scenario: Idempotência quando a tag já existe ou a versão não mudou
- **WHEN** um push em `migracoes/` não eleva a maior versão ou a tag `schema-v{N}` já existe local ou remotamente
- **THEN** o utilitário SHALL encerrar com código `0` sem sobrescrever nem recriar tags existentes
