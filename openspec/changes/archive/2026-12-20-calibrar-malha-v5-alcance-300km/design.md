## Context

Com 19 rotas reais coletadas sem trânsito em um domingo saindo de Belo Horizonte, verificamos empiricamente que `a_lat = 0,60 m/s²` já modela bem serras sinuosas (ex.: Ferros), mas o fator `0,92` aplicado antes da curvatura sobre `maxspeed` rural introduzia um desconto duplo que elevava o pior erro para `28,4 min` (São João del Rei) e `12 min` (Ouro Preto). Além disso, testes reais na Overpass API mostraram que estender apenas rodovias troncais (`motorway`, `trunk`, `primary` e `_link`) para uma BBox de `250 km` (cobrindo `300 km` de estrada) funciona até no pior caso de densidade do Brasil (Paraisópolis, cobrindo SP + RJ + Campinas) dentro de `90s`, acrescentando apenas `~66` nós por croqui (`+14%`) quando amostrado em grade `0.36°`.

## Goals / Non-Goals

**Goals:**
- Estender a previsão de tempo por estrada até `300 km` (destravando Arcos, Diamantina e outros destinos de bate-volta/fim de semana) com crescimento mínimo (`~+14%`) na database e no `catalogo.db`.
- Manter 100% de determinismo e deduplicação de nós entre Anéis 1, 2, 3 e 4 (grade `0.36° = 2 × 0.18°` e grau estável por camada `rank <= 2`).
- Remover o desconto duplo em `maxspeed` rural (`v5`), derrubando o erro máximo de `28,4 min` para `~20,8 min` sem degradar o MAE geral (`~7,7 min`).

**Non-Goals:**
- Alterar o contrato Protobuf ou SQLite em `aresta_api`.
- Baixar vias `secondary` acima de `150 km` (evita explosão de payload na Grande SP/RJ).

## Decisions

### 1. Consulta Overpass em 4 Bounding Boxes Disjuntas (`timeout: 90s`)
- `4 km`: `residential|living_street|road|track|service|unclassified`
- `60 km`: `tertiary`, `tertiary_link`
- `150 km`: `secondary`, `secondary_link`
- `250 km` (`RAIO_ANEL_4_KM_PADRAO = 250.0`): `motorway`, `motorway_link`, `trunk`, `trunk_link`, `primary`, `primary_link`
- `[out:json][timeout:90];` e `timeout_segundos: int = 90` como padrão em `ClienteOverpass`.

### 2. Anel 4 (`0.36°`, `rank <= 2`, até `300 km` de estrada) e Grau Estável por Camada
- `configuracoes_aneis` passa a incluir `(4, 0.36, 2)` para nós com `150.0 < dist_reta_km <= RAIO_ANEL_4_KM` (`250.0 km`) e `distancias_estrada[nid] <= 300_000.0`.
- Como `0.36°` é múltiplo exato (`2×`) de `0.18°`, toda célula do Anel 4 elege exatamente um dos vencedores das 4 células do Anel 3 quando há sobreposição entre picos.
- Para garantir invariância de `grau_estavel` entre a BBox de `150 km` (que possui `secondary`) e a de `250 km` (que possui apenas `motorway..primary_link`), `limite_rank_grau` passa a ser `2` para `rank <= 2`, `3` para `rank == 3`, `4` para `rank == 4` e `6` para `rank >= 5`.

### 3. Remoção do Desconto Duplo em `maxspeed` Rural (Candidato X)
- Em `calcular_velocidade_sem_transito_kmh`, rodovias rurais com `maxspeed` explícito passam a usar `max(15.0, min(98.0, round(maxspeed_num, 1)))` em vez de `round(maxspeed_num * 0.92, 1)`, mantendo `a_lat = 0.60 m/s²` para descontar fisicamente trechos sinuosos.

## Risks / Trade-offs

- **[Risco] Regeneração das 36 malhas com BBox de `250 km` requer novas consultas Overpass (sem reaproveitar cache de `150 km`)** → **Mitigação**: Cachear respostas `v5` por coordenada `(lat_e7, lon_e7)` para evitar duplicação em picos de mesma coordenada e usar retry exponencial com failover automático entre os 3 espelhos.
