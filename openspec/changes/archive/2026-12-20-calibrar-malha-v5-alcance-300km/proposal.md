## Why

A calibração `v4` reduziu o erro médio absoluto (MAE) para `7,7 min` nos 19 picos de referência sem trânsito saindo de Belo Horizonte, mas deixou dois pontos de melhoria de alto impacto:
1. **Alcance de `200 km` deixava de fora bate-voltas de fim de semana** como os 4 setores de Arcos (`222–235 km` por estrada) e Diamantina (`~235 km`).
2. **Desconto duplo em rodovias rurais com `maxspeed` explícito** (`maxspeed * 0,92` somado à desaceleração física por curvatura) aumentava desnecessariamente o erro de cauda em rotas como Ouro Preto (`+12 min`) e São João del Rei (`+28 min`).

## What Changes

- Incrementa `VERSAO_ATUAL_MALHA_ESTRADA = 5` em `scripts/gerar_malha_estrada_lib.py`.
- Estende o alcance rodoviário de `200 km` para **`300 km`** (`DISTANCIA_MAXIMA_ESTRADA_METROS = 300_000.0`) adicionando um **Anel 4** (`150–250 km` em linha reta, passo `0.36°` alinhado em blocos `2×2` ao Anel 3, `rank <= 2` cobrindo apenas `motorway`, `trunk`, `primary` e seus `_link`), com grau de cruzamento estável refinado por camada (`rank <= 2` conta apenas vizinhos `rank <= 2`).
- Eleva o timeout padrão da consulta Overpass QL de `60s` para **`90s`** em `geoespacial/cliente_overpass.py` (comportando com folga regiões densas como SP+RJ+MG em `250 km`).
- Remove o desconto duplo de `-8%` em rodovias rurais com `maxspeed` explícito (`vel = max(15.0, min(98.0, round(maxspeed_num, 1)))`), delegando a desaceleração das curvas integralmente ao limitador físico por raio de curvatura ($a_{\text{lat}} = 0{,}60\text{ m/s}^2$).
- Regenera em lote todas as 36 malhas `database/*/malha_estrada.yaml` para `v5` e recompila `generated/`.

## Capabilities

### New Capabilities
*(nenhuma)*

### Modified Capabilities
- `malha-estrada-osm-precomputada`: adiciona Anel 4 (`150–250 km`, `0.36°`, `rank <= 2`, até `300 km` de estrada), timeout Overpass de `90s`, calibração `v5` sem desconto duplo em `maxspeed` rural e versão `VERSAO_ATUAL_MALHA_ESTRADA = 5`.

## Impact

- `geoespacial/cliente_overpass.py` e `geoespacial/cliente_overpass_test.py`
- `scripts/gerar_malha_estrada_lib.py`, `scripts/gerar_malha_estrada_lib_test.py` e fixtures de versão nos testes afetados
- Todos os 36 arquivos `database/*/malha_estrada.yaml` e artefatos compilados em `generated/`
