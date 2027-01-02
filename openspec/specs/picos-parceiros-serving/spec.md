# picos-parceiros-serving Specification

## Purpose

Define o cadastro declarativo isolado de picos públicos parceiros (`parceiros/*.yaml` sob ODbL 1.0), validação cruzada bidirecional com `database/`, conformidade territorial `WeatherNext 3`, verificação/preenchimento SRTM via AWS Terrarium, compilação determinística de `picos_parceiros.binarypb` e pipelines leves de CI (PMA-0068).

## Requirements

### Requirement: Cadastro Declarativo Isolado e Licenciamento ODbL de Picos Parceiros
O sistema MUST armazenar picos públicos de parceiros exclusivamente em arquivos YAML sob `parceiros/` (fora de `database/`) com cabeçalho `# SPDX-License-Identifier: ODbL-1.0` e Copyright válidos, utilizando `uid` NanoID de 14 caracteres Base62 e jamais misturando esses pontos em `indice.binarypb` ou `catalogo.db`.

#### Scenario: Diretório de parceiros isolado do catálogo editorial
- **WHEN** um arquivo `parceiros/<origem>.yaml` válido com cabeçalho SPDX ODbL-1.0 é compilado
- **THEN** seus picos são serializados exclusivamente em `picos_parceiros.binarypb`, sem aparecer em `indice.binarypb`, `indice.yaml` nem `catalogo.db`.

#### Scenario: Catálogo de parceiros inicialmente vazio
- **WHEN** o diretório `parceiros/` não possui arquivos YAML de picos
- **THEN** o validador de cabeçalhos aprova a ausência de YAMLs e o compilador gera um `CatalogoPicosParceiros` válido com lista `picos` vazia e `gerado_em` em ISO 8601 UTC.

#### Scenario: Rejeição de arquivo parceiro sem cabeçalho SPDX ODbL-1.0
- **WHEN** um arquivo `parceiros/<origem>.yaml` omite `# SPDX-License-Identifier: ODbL-1.0` ou a linha de Copyright do projeto
- **THEN** a validação de cabeçalhos falha explicitamente indicando o arquivo infrator.

### Requirement: Schema Estrito e Proteção de Privacidade contra Registros Privados
O sistema MUST impor schema YAML estrito em `parceiros/*.yaml` (rejeitando chaves desconhecidas como `tipo`) e MUST proibir a inclusão de qualquer registro privado ou identificado como `residencia_camera` em `parceiros/` e em `picos_parceiros.binarypb`.

#### Scenario: Rejeição de chave desconhecida ou registro residencia_camera
- **WHEN** um arquivo em `parceiros/` inclui chave fora do schema permitido (ex.: `tipo: residencia_camera`) ou usa `residencia_camera` em `origem`, `nome` ou nome de arquivo
- **THEN** a validação falha explicitamente com erro de validação de dados (exit code `10`) e impede a compilação do catálogo.

### Requirement: Validação Cruzada Bidirecional de UID e Proximidade com Croquis Oficiais
O sistema MUST garantir unicidade global de `uid` entre `parceiros/` e todos os UIDs de `database/` (croquis, setores, grupos, escaladas, POIs, páginas, patrocinadores e navegação) e MUST validar proximidade `< 200 m` (Haversine, convertendo coordenadas E7 de `croqui.yaml` para graus) nos dois sentidos (PRs de `parceiros/` e PRs de `database/`).

#### Scenario: Rejeição de UID inválido ou colisão com qualquer entidade de database/
- **WHEN** um pico em `parceiros/` declara `uid` fora do padrão Base62 de 14 caracteres ou já utilizado por qualquer croqui ou subentidade em `database/` ou por outro pico em `parceiros/`
- **THEN** a validação falha explicitamente indicando o conflito.

#### Scenario: Rejeição de pico parceiro a menos de 200 metros de croqui publicado
- **WHEN** um pico em `parceiros/` está a menos de `200 m` de um croqui em `database/` com `publicar_croqui: true` e `localizacao` E7 válida
- **THEN** a validação falha explicitamente informando a distância e orientando referenciar o `croqui_uid` oficial de `database/`.

#### Scenario: Tratamento de croquis rascunho e sem localização em database/
- **WHEN** existem croquis em `database/` sem `localizacao` preenchida ou com `publicar_croqui` ausente/`false` (rascunhos)
- **THEN** croquis sem `localizacao` são ignorados sem erro na checagem de distância e croquis rascunho a menos de `200 m` emitem apenas aviso (mantendo a checagem estrita de unicidade de `uid`).

#### Scenario: Validação em PR de database/ e promoção parceiro para oficial
- **WHEN** uma PR altera `database/**` criando um croqui com `uid` ou coordenada `< 200 m` ainda presente em `parceiros/`
- **THEN** o validador de PR do database falha com exit code `10` orientando remover o registro de `parceiros/` na mesma PR; quando a PR move o `uid` para `database/` e remove o registro de `parceiros/` simultaneamente, a validação aprova.

### Requirement: Restrição Geográfica de Países da Licença WeatherNext 3
O sistema MUST rejeitar picos parceiros localizados em países restritos pela licença do Google DeepMind WeatherNext 3 (`JP`, `KR`, `ID`, `CU`, `IR`, `KP`, `SY`, `RU`, `BY`), verificando tanto `pais_iso2` quanto a coerência geográfica das coordenadas.

#### Scenario: Rejeição por código pais_iso2 restrito
- **WHEN** um pico em `parceiros/` declara `pais_iso2` pertencente ao conjunto restrito (`JP`, `KR`, `ID`, `CU`, `IR`, `KP`, `SY`, `RU`, `BY`)
- **THEN** a validação falha explicitamente bloqueando o cadastro.

#### Scenario: Rejeição por coordenada incoerente ou em território restrito
- **WHEN** um pico em `parceiros/` declara `pais_iso2: "BR"` fora da envoltória territorial do Brasil ou informa coordenadas dentro das caixas interiores de um país restrito
- **THEN** a validação falha explicitamente acusando incoerência geográfica ou país restrito.

### Requirement: Validação e Preenchimento de Altitude via Relevo SRTM
O sistema MUST exigir `altitude_m` numérico finito entre `-500 m` e `9.000 m`, MUST consultar o relevo SRTM (AWS Terrarium `z=14`) por padrão no validador de CI rejeitando divergências acima de `300 m` e MUST oferecer preenchimento automático de altitudes ausentes.

#### Scenario: Rejeição de altitude ausente, não finita ou divergente do SRTM
- **WHEN** um pico em `parceiros/` omite `altitude_m`, informa valor fora de `[-500, 9000]` ou diverge em mais de `300 m` da cota SRTM amostrada via Terrarium
- **THEN** a validação falha explicitamente com erro de validação (exit code `10`).

#### Scenario: Falha de rede ou HTTP ao consultar SRTM classificada como erro interno
- **WHEN** a consulta ao relevo Terrarium falha por erro HTTP ou de rede durante a validação no CI
- **THEN** o sistema imprime diagnóstico detalhado em `stderr` e encerra com código de erro interno (`2`, disparando a sentinela `[ERRO_INTERNO_CI]` do GitHub Actions), jamais mascarando a falha como recusa de dados (`10`).

#### Scenario: Preenchimento automático de altitudes via SRTM
- **WHEN** o comando de preenchimento SRTM é executado sobre um arquivo `parceiros/<origem>.yaml` com picos sem `altitude_m`
- **THEN** o sistema amostra a elevação no mosaico Terrarium (`z=14`) com cache por tile e grava `altitude_m` preenchida preservando cabeçalho SPDX e campos existentes.

### Requirement: Compilação Determinística, Isolada do Editor e Validação Leve em CI
O sistema MUST compilar `picos_parceiros.binarypb` ordenado deterministicamente por `uid` com idempotência binária sem alterar `deploy()` usado pelo Editor Desktop, e MUST validar e integrar PRs exclusivas de `parceiros/**` em workflows leves sem Qt nem segredos.

#### Scenario: Idempotência binária quando parceiros não mudam
- **WHEN** o compilador de picos parceiros é executado novamente sem alterações no conjunto validado de picos em `parceiros/`
- **THEN** `generated/picos_parceiros.binarypb` preserva o `gerado_em` anterior e permanece byte-a-byte idêntico.

#### Scenario: Isolamento total do Editor Desktop em deploy()
- **WHEN** `scripts/deploy_generated.py:deploy()` é invocado para compilar um croqui individual (ex.: Editor Desktop ou `agente_feedback`)
- **THEN** a rotina não lê nem valida `parceiros/`, preservando `picos_parceiros.binarypb` no manifesto apenas se já existir no diretório de saída.

#### Scenario: Pull Request alterando apenas parceiros
- **WHEN** uma Pull Request modifica apenas arquivos em `parceiros/**`
- **THEN** o workflow dedicado valida `parceiros/` contra `database/` e SRTM sem instalar Qt nem exigir secrets, e o integrador compila apenas `--apenas-parceiros` atualizando `generated/picos_parceiros.binarypb` e `generated/arquivos_serving.yaml`.
