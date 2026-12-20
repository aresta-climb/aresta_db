## Why

Comparando as estimativas da `v3` contra 17 rotas reais do Google Maps saindo de Belo Horizonte, identificamos desvios expressivos em rodovias federais e estaduais (ex.: Ouro Preto `+47 min` e São João del Rei `+59 min`) causados por três distorções no modelo de ponderação de arestas:
1. `lit=yes` enquadrava até `motorway` de `100 km/h` (ex.: BR-040) como via urbana de `60 × 0.62 = 37,2 km/h`.
2. `maxspeed <= 60` classificava rodovias rurais sem semáforo (ex.: `17,9 km` da BR-356 e `44,2 km` da BR-383) como avenidas urbanas (`37,2 km/h`).
3. A penalidade de cruzamento (`+4s` em `grau >= 3`) incidia sobre rodovias `primary` rurais (`+13 min` falsos na BR-356), enquanto estradas de serra sinuosas marcadas com `maxspeed=80` (ex.: MGC-120 em Ferros e MG-435 em Caeté) não recebiam desaceleração física pela curvatura da geometria.

## What Changes

- **Classificação urbana precisa (`eh_via_urbana` e `calcular_velocidade_sem_transito_kmh`)**:
  - `motorway` e `motorway_link` nunca são tratados como vias urbanas semaforizadas.
  - Rodovias rurais com `maxspeed <= 60` e sem contexto urbano não recebem desconto urbano; vias urbanas (`0.58 × min(60, maxspeed)`) restringem-se a ruas locais (`residential`/`living_street`/`service`/`road`), vias iluminadas (`lit=yes`) fora de `motorway` com `maxspeed <= 70` (ou ausente), e vias sem `ref` rodoviário cujo nome indique logradouro urbano (`Avenida`, `Rua`, `Alameda`, `Praça`, `Travessa`) com `maxspeed <= 70`.
  - Rodovias abertas com `maxspeed` utilizam cruzeiro realista (`0.92 × maxspeed`, teto `95 km/h`) e tetos por classe calibrados (`motorway=90`, `trunk=78`, `primary=68`, `secondary=55`, `tertiary=42`, `unclassified=35 km/h`).
- **Limitação física por raio de curvatura da geometria OSM (`_calcular_raios_curvatura_segmentos`)**:
  - Estima o raio de curvatura $R$ sobre janela deslizante de `±120 m` em cada `way` e limita a velocidade física do segmento a $v_{\text{curva}} = \sqrt{a_{\text{lat}} \cdot R}$ (`a_lat = 0.60 m/s²`, mínimo `15 km/h`), desacelerando curvas fechadas de serra sem afetar retas de rodovia.
- **Penalidade de cruzamentos restrita a nós urbanos (`+2.0s` por extremidade em nós urbanos com `grau >= 3`)** e incremento de `VERSAO_ATUAL_MALHA_ESTRADA = 4`.
- **Regeneração em lote** das malhas existentes em `database/*/malha_estrada.yaml` para `v4` e recompilação de `generated/`.

## Capabilities

### New Capabilities
- Nenhuma nova capability.

### Modified Capabilities
- `malha-estrada-osm-precomputada`: Atualiza ponderação de arestas com classificação urbana precisa, limitação física por raio de curvatura, penalidade de cruzamento restrita a nós urbanos e versão `4`.

## Impact

- **`aresta_db`**: `scripts/gerar_malha_estrada_lib.py`, testes relacionados, `database/*/malha_estrada.yaml` e artefatos em `generated/`.
