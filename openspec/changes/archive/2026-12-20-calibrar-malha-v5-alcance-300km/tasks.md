## 1. Testes Automatizados (TDD - Red)

- [x] 1.1 Atualizar `geoespacial/cliente_overpass_test.py`, `scripts/gerar_malha_estrada_lib_test.py` e fixtures de versão nos testes afetados validando `[timeout:90]`, 4 Bounding Boxes (`4/60/150/250 km`), `DISTANCIA_MAXIMA_ESTRADA_METROS == 300_000.0`, `VERSAO_ATUAL_MALHA_ESTRADA == 5`, amostragem do Anel 4 (`0.36°`, `rank <= 2`), grau estável para `rank <= 2` e `maxspeed` rural sem desconto duplo.

## 2. Implementação (Green & Refactor)

- [x] 2.1 Atualizar `geoespacial/cliente_overpass.py` (`RAIO_ANEL_4_KM_PADRAO = 250.0`, 4 BBoxes disjuntas e timeout padrão `90s`) e `scripts/gerar_malha_estrada_lib.py` (`VERSAO_ATUAL_MALHA_ESTRADA = 5`, Anel 4 `0.36°`/`300 km`, grau estável `rank <= 2` e `maxspeed` rural `× 1.00` com teto `98.0`).
- [x] 2.2 Validar 100% de cobertura em `geoespacial/cliente_overpass.py` e `scripts/gerar_malha_estrada_lib.py`, executar `pytest`, `ruff check`, `ruff format --check` e `mypy`.

## 3. Regeneração em Lote e Compilação do Catálogo

- [x] 3.1 Regenerar todas as 36 malhas `database/*/malha_estrada.yaml` para `v5` (com novas queries Overpass de `250 km`), recompilar `generated/` com `scripts/deploy_generated.py` e validar os 20 picos de referência + Arcos e Diamantina saindo de Belo Horizonte.
