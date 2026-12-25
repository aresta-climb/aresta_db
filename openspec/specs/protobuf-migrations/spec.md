# protobuf-migrations Specification

## Purpose
Define o mecanismo de versionamento sequencial e execução de migrações determinísticas offline para os dados do croqui.
## Requirements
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

### Requirement: Versionamento por Números Sequenciais
Toda migração SHALL ser identificada unicamente por um número sequencial de 4 dígitos prefixado no nome do seu arquivo script (ex: `0001_descricao.py`).

#### Scenario: Ordenação numérica de migrações
- **WHEN** o motor varre a pasta `/migracoes/`
- **THEN** ele SHALL ordenar os arquivos de migração numericamente para garantir a ordem exata de desenvolvimento

### Requirement: Testes Unitários de Migração
Todo script de migração `XXXX_descricao.py` (onde `XXXX` são os 4 dígitos sequenciais) SHALL ter um arquivo de teste correspondente nomeado `XXXX_descricao_test.py`.

#### Scenario: Validação automática de migração
- **WHEN** a suíte de testes é executada via Pytest
- **THEN** cada teste de migração SHALL usar os helpers de `scripts/helpers_migracao.py` para criar um croqui de teste temporário, aplicar a migração correspondente e validar a integridade dos dados migrados

#### Scenario: Garantir unicidade de IDs de migração
- **WHEN** a suíte de testes analisa todos os arquivos na pasta `/migracoes/`
- **THEN** o validador SHALL confirmar que nenhum ID (prefixo de 4 dígitos) está duplicado entre os arquivos de migração

### Requirement: Migração de Seções Textuais para Botões
O sistema SHALL migrar a estrutura legada de arquivos de seções textuais para o novo formato de botões interativos no schema do croqui.

#### Scenario: Conversão de secoes_textuais para botoes
- **WHEN** um croqui contendo a chave `secoes_textuais` (ou `arquivos_markdown`) é migrado pelo script de botões
- **THEN** o sistema SHALL mover o título para `Botao.texto` e o caminho do arquivo para `Botao.destino.secao_textual.caminho`
- **AND** remover as chaves `secoes_textuais` e `arquivos_markdown` antigas do `croqui.yaml`

### Requirement: Documentação de Política de Migrações
O sistema SHALL possuir documentação explícita na pasta `docs/` sobre a política de execução e criação de scripts de migração, de forma a instruir desenvolvedores sobre como lidar com quebras de schema (breaking changes) no `croqui.proto`.

#### Scenario: Consulta à documentação de migração
- **WHEN** um desenvolvedor precisa introduzir uma breaking change
- **THEN** ele lê a documentação em `docs/politica_migracoes.md` (ou similar) para entender como nomear o arquivo de migração (ex: `0002_descricao.py`) e como testá-lo

### Requirement: Migração de POIs Retangulares em Mapas
O sistema SHALL fornecer um script de migração para atualizar instâncias antigas da chave `"box"` nos arquivos JSON de mapas para a nova chave `"retangulo"`.

#### Scenario: Conversão de box para retangulo no JSON raw
- **WHEN** o script de migração processa um diretório de arquivos JSON (ex: `raw_mapas/`)
- **THEN** o script SHALL identificar qualquer objeto de ponto de interesse contendo a chave `"box"` e renomear essa chave para `"retangulo"`
- **AND** o script SHALL manter todos os valores internos inalterados.

### Requirement: Migração de Coordenadas e Trilhas para Mapa de Navegação do Pico
O sistema SHALL fornecer `0006_migrar_navegacao_pico.py` (e `0006_migrar_navegacao_pico_test.py`) para migrar `localizacao_estacionamento`, `localizacao_escalada` e `trilhas` de `Setor` e `Grupo` para `Pico.mapa_navegacao` (`mapa_navegacao.yaml`), deduplicando estacionamentos, vinculando `alvo_uid` e removendo as chaves legadas.

#### Scenario: Conversão de setores com estacionamento compartilhado e trilhas legadas
- **WHEN** a migração `0006` processa um croqui cujos setores possuem `localizacao_estacionamento` idênticas, `localizacao_escalada` distintas e entradas em `trilhas`
- **THEN** o script gera `mapa_navegacao.yaml` referenciado no `Pico` contendo um único `EstacionamentoPico` deduplicado, `PontoDestinoEscalada` apontando para o `uid` de cada setor, os trechos convertidos e remove `localizacao_estacionamento`, `localizacao_escalada` e `trilhas` dos arquivos dos setores atualizando `ultima_migracao` para `6`

#### Scenario: Idempotência em croqui sem dados legados de trilha ou coordenadas de setor
- **WHEN** a migração `0006` processa um croqui onde nenhum setor ou grupo possui coordenadas legadas ou `trilhas`
- **THEN** o script preserva os setores intactos sem criar `mapa_navegacao.yaml` vazio desnecessário e atualiza `ultima_migracao` para `6`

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
