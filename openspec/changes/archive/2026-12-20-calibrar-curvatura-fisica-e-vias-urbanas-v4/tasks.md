## 1. Testes Automatizados (TDD - Red)

- [x] 1.1 Atualizar `scripts/gerar_malha_estrada_lib_test.py` (e fixtures de versão nos testes afetados) validando `VERSAO_ATUAL_MALHA_ESTRADA == 4`, preservação de velocidade rodoviária em `motorway` iluminada e rodovias rurais com `maxspeed=60`, classificação urbana por `lit=yes` e nome de avenida sem `ref`, limitação física de velocidade em curvas fechadas (`_calcular_raios_curvatura_segmentos`) e penalidade de cruzamento restrita a nós urbanos.

## 2. Implementação (Green & Refactor)

- [x] 2.1 Implementar `VERSAO_ATUAL_MALHA_ESTRADA = 4`, `eh_via_urbana`, `calcular_velocidade_sem_transito_kmh`, `_calcular_raios_curvatura_segmentos` e penalidade restrita a nós urbanos em `scripts/gerar_malha_estrada_lib.py`.
- [x] 2.2 Validar 100% de cobertura em `scripts/gerar_malha_estrada_lib.py`, executar `pytest`, `ruff format`, `ruff check` e `mypy`.

## 3. Regeneração em Lote e Compilação do Catálogo

- [x] 3.1 Regenerar todas as malhas `database/*/malha_estrada.yaml` para `v4`, recompilar `generated/` com `scripts/deploy_generated.py` e validar a aproximação dos 17 tempos reais de referência a partir de Belo Horizonte.
