# protobuf-migrations Specification

## Purpose
Define o mecanismo de versionamento sequencial e execução de migrações determinísticas offline para os dados do croqui.
## Requirements
### Requirement: Motor de Migração Sequencial
O sistema SHALL disponibilizar um motor de migração offline que identifica, ordena e executa scripts de migração de forma sequencial em cada croqui desatualizado. A execução deve ocorrer automaticamente em duas situações: no deploy/compilação e ao abrir um croqui no Editor. A localização dos scripts de migração e a consulta de versão máxima SHALL funcionar de maneira resiliente tanto em ambiente de desenvolvimento quanto em distribuições compiladas/empacotadas (PyInstaller).

#### Scenario: Execução de migrações pendentes
- **WHEN** um croqui com `ultima_migracao` antiga é processado
- **THEN** o motor SHALL executar sequencialmente todos os scripts da pasta `/migracoes/` cujos números de versão sejam superiores à `ultima_migracao` registrada no croqui
- **AND** o motor SHALL atualizar o valor de `ultima_migracao` em `croqui.yaml` para o número do último script executado com sucesso

#### Scenario: Ignorar migrações já aplicadas
- **WHEN** todos os scripts em `/migracoes/` têm números menores ou iguais à `ultima_migracao` registrada no croqui
- **THEN** o motor SHALL ignorar a execução desses scripts e prosseguir com o fluxo normal

#### Scenario: Resolução de scripts em ambiente empacotado
- **WHEN** o motor de migração ou a consulta de versão máxima for invocada dentro de um aplicativo empacotado
- **THEN** o sistema SHALL localizar os scripts embutidos no pacote ou realizar fallback seguro para o diretório de migrações do repositório base sincronizado localmente
- **AND** retornar a versão correta da última migração sem retornar 0 indevidamente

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
