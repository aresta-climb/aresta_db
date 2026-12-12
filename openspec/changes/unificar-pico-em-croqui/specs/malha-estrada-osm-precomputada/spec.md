# Spec Delta

## MODIFIED Requirements

### Requirement: Persistência pré-computada da malha rodoviária no modelo do Pico
`Croqui` SHALL declarar `ArquivoMalhaEstrada malha_estrada` (`caminho` em `croqui.yaml` apontando para `malha_estrada.yaml` com SPDX `ODbL-1.0` e `MalhaEstrada conteudo` expandido em `compilado.binarypb` e espelhado em `picos[0]`). A malha SHALL ser sincronizada quando tiver nós, referência igual a `croqui.localizacao` e `duracao_minutos > 0` para `distancia_metros > 0`, e integralmente atualizada quando `versao >= VERSAO_ATUAL_MALHA_ESTRADA` (`3`).

#### Scenario: Serialização separada em malha_estrada.yaml e linkagem no croqui.yaml
- **WHEN** um croqui possui `croqui.malha_estrada.conteudo` preenchido com pontos rodoviários e é salvo pelo Editor ou processado pelo pipeline
- **THEN** `database/<id>/croqui.yaml` armazena apenas `malha_estrada: { caminho: malha_estrada.yaml }` na raiz e os pontos (junto com `versao: 3`) são gravados em `database/<id>/malha_estrada.yaml` com cabeçalho SPDX ODbL-1.0.

#### Scenario: Hidratação em memória ao abrir no Editor e expansão no compilado.binarypb
- **WHEN** o Editor carrega `database/<id>/croqui.yaml` ou `compilar_croqui` gera `compilado.binarypb`
- **THEN** o arquivo referenciado em `malha_estrada.caminho` é lido do disco e hidratado em `croqui.malha_estrada.conteudo`.

#### Scenario: Validação de sincronia entre a malha pré-computada e a localização atual do pico
- **WHEN** `croqui.malha_estrada.conteudo` possui ao menos um nó, todos os nós com `distancia_metros > 0` possuem `duracao_minutos > 0`, `latitude_referencia_e7 == croqui.localizacao.latitude`, `longitude_referencia_e7 == croqui.localizacao.longitude` e `versao >= 3`
- **THEN** o sistema considera a malha rodoviária válida e integralmente atualizada para a localização atual do croqui.

#### Scenario: Detecção de malha defasada após alteração de coordenada do pico
- **WHEN** a coordenada `croqui.localizacao` é alterada para um novo par `(latitude, longitude)` diferente de `(latitude_referencia_e7, longitude_referencia_e7)`, ou existe algum nó com `distancia_metros > 0` cujo `duracao_minutos <= 0`, ou `versao < 3`
- **THEN** o sistema identifica que a malha pré-computada está desatualizada (exibindo alerta específico de versão ou ausência no card de localização do croqui, no Painel de Qualidade e no deploy, mas mantendo a exportação para o catálogo caso a coordenada e `duracao_minutos` sejam válidos).
