# Spec Delta

## MODIFIED Requirements

### Requirement: Detalhamento de estilo em pré-computados
O sistema SHALL expor nas estruturas de Pré-computados (`PrecomputadosSetor`, `PrecomputadosGrupo`, `PrecomputadosCroqui` na raiz do `Croqui` e `PrecomputadosResumoCroqui` no índice) a contagem de cada modalidade de escalada, espelhando `Croqui.precomputados` em `picos[0].precomputados` durante o *dual-write* `v4`.

#### Scenario: Compilação de croqui com estilos mistos
- **WHEN** um setor possui uma via esportiva, um boulder e uma via de múltiplas enfiadas
- **THEN** o nó compilado do setor e `Croqui.precomputados` registram os contadores `total_esportivas = 1`, `total_boulders = 1` e `total_multiplas_enfiadas = 1`
- **AND** o índice final (`ResumoCroqui.precomputados`) propaga essas somatórias corretamente

#### Scenario: Omissão de contadores zerados
- **WHEN** um croqui não possui nenhum boulder catalogado
- **THEN** o campo `total_boulders` de `Croqui.precomputados` é omitido no YAML/JSON devido à sua nulidade, economizando tamanho de payload
