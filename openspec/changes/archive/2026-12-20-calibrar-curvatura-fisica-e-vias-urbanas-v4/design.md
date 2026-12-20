## Context

A calibração da `v3` superestimou em 30%–41% rotas rodoviárias importantes (Ouro Preto e São João del Rei) porque (1) `lit=yes` truncava até `motorway` de `100 km/h` para `37,2 km/h`, (2) `maxspeed <= 60` derrubava rodovias rurais sem semáforo (`BR-356`, `BR-383`) para `37,2 km/h`, (3) cruzamentos `grau >= 3` em `primary` rural somavam `+13 min` falsos e (4) serras sinuosas marcadas com `maxspeed=80` (`MGC-120` em Ferros, `MG-435` em Caeté) não consideravam o raio real das curvas.

## Goals / Non-Goals

**Goals:**
- Reduzir o erro médio absoluto (MAE) frente ao Google Maps de `~28 min` para `~8 min` nas rotas de contraste sem sobreajuste regional.
- Usar apenas física geométrica (raio de curvatura $R$) e tags padrão do OpenStreetMap (`highway`, `surface`, `tracktype`, `lit`, `ref`, `name`, `junction`, `maxspeed`).
- Incrementar `VERSAO_ATUAL_MALHA_ESTRADA = 4` e regenerar em lote as 36 malhas já cadastradas.

**Non-Goals:**
- Consultar trânsito em tempo real ou alterar o contrato binário/SQLite em `aresta_api`.

## Decisions

### 1. Classificação Urbana Precisa (`eh_via_urbana`)
- `motorway` e `motorway_link` nunca são classificados como vias urbanas semaforizadas.
- Ruas locais (`residential`, `living_street`, `service`, `road`) são sempre urbanas.
- Vias `trunk`..`unclassified` com `maxspeed` ausente ou `<= 70 km/h` são urbanas quando possuem `lit=yes` (ou equivalente) OU quando não possuem `ref` rodoviário e o `name` começa por prefixo de logradouro urbano (`Avenida`, `Av.`, `Rua`, `R.`, `Alameda`, `Praça`, `Travessa`).
- Vias urbanas usam `max(15.0, min(teto_classe, round(min(60.0, maxspeed) * 0.58, 1)))`. Rodovias abertas com `maxspeed` usam `max(15.0, min(95.0, round(maxspeed * 0.92, 1)))`.

### 2. Limitação Física por Raio de Curvatura (`_calcular_raios_curvatura_segmentos`)
- Para cada `way`, calcula-se o ângulo de deflexão em radianos em cada vértice interno e, via somas prefixadas de distância e ângulo numa janela deslizante de `±120 m` centrada em cada segmento, obtém-se $R = \Delta s / \Delta\theta$.
- A velocidade do segmento é limitada por $v_{\text{curva}} = \sqrt{a_{\text{lat}} \cdot R} \times 3{,}6$ com `ACELERACAO_LATERAL_CURVA_MS2 = 0.60` (piso de `15.0 km/h`).

### 3. Penalidade de Cruzamento Restrita a Nós Urbanos
- Apenas nós pertencentes a vias urbanas (`eh_via_urbana(tags) == True`) com `len(adjacencia[nid]) >= 3` recebem `+2.0s` por extremidade (`+4.0s` por cruzamento urbano atravessado), zerando a penalidade em rodovias rurais abertas.

## Risks / Trade-offs

- **[Risco] Regeneração em lote de 36 croquis na Overpass API** → **Mitigação**: Reutilizar o cache local de coordenadas idênticas e os 5 grafos já coletados, executando sequencialmente com failover automático entre os 3 espelhos Overpass.
