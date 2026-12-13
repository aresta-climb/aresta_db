# Tasks

## 1. Provedor Bing/Esri, QuadKey, Detector Universal, Supersampling e Cache/Unzoom (`editor/core`)

- [x] 1.1 Evoluir com TDD 1:1 `editor/core/provedor_tiles_satelite.py` e `editor/core/provedor_tiles_satelite_test.py` definindo `TEMPLATE_PADRAO_BING_AERIAL` e `ATRIBUICAO_PADRAO_BING` como padrão de fábrica (mantendo `TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY` e `ATRIBUICAO_PADRAO_ESRI`), implementando `xyz_para_quadkey` e validação `{q}` ou `{z}`/`{x}`/`{y}`/`{tms_y}`, aplicando `math.ceil(z_continuo - 0.15)` em `calcular_zoom_satelite_viewport`, corrigindo `eh_tile_placeholder_sem_dados` para capturar *placeholders* com artefato pontual colorido (Esri) e fundo bege indexado (Bing), ampliando o cache padrão para `4.096` tiles e adicionando `obter_descendentes_completos_em_cache` (`z + 1` / `z + 2`), verificando com `uv run pytest editor/core/provedor_tiles_satelite_test.py`
- [x] 1.2 Atualizar em paridade de contrato `editor/core/provedor_tiles_satelite_fake.py` e `editor/core/provedor_tiles_satelite_fake_test.py` com padrão `Bing Aerial`, suporte a preset `Esri` e URLs customizadas `{q}`, `{z}/{x}/{y}` e `{tms_y}`, e `obter_descendentes_completos_em_cache`, verificando com `uv run pytest editor/core/provedor_tiles_satelite_fake_test.py`

## 2. Seletor de Provedores (`Bing`, `Esri`, `URL Customizada`) e Canvas 60fps sem Grade Branca (`editor/views`)

- [x] 2.1 Evoluir com TDD 1:1 `editor/views/dialogos/dialogo_fonte_satelite.py` e `editor/views/dialogos/dialogo_fonte_satelite_test.py` adicionando `combo_provedor` (`Bing Aerial`, `Esri World Imagery` e `URL Customizada`) em sincronia bidirecional com `campo_url` e botão de restaurar padrão `Bing Aerial`, verificando com `uv run pytest editor/views/dialogos/dialogo_fonte_satelite_test.py`
- [x] 2.2 Evoluir com TDD 1:1 `editor/views/canvas_geografico_navegacao.py`, `editor/views/canvas_geografico_navegacao_test.py`, `editor/views/widget_editor_navegacao.py`, `editor/views/widget_editor_navegacao_test.py`, `editor/views/dialogos/dialogo_wizard_integracao_gpx_test.py` e `editor/views/README.md` com orçamento de `256` tiles no *viewport*, projeção `float64` contínua (`graus_para_cena`) + sobreposição anti-fresta contra linhas brancas, cache LRU de `512` `QPixmap`s decodificados e reuso automático de filhos/netos em cache no *unzoom* curto sem rede, verificando com `uv run pytest editor/views/canvas_geografico_navegacao_test.py editor/views/widget_editor_navegacao_test.py editor/views/dialogos/dialogo_wizard_integracao_gpx_test.py`

## 3. Verificação Integrada de Cobertura 100%, Tipagem e Linter

- [x] 3.1 Executar bateria integrada de cobertura 100%, `ruff check`, `ruff format --check`, `mypy` e guardiões arquiteturais nos módulos alterados, verificando saída limpa em `uv run pytest --cov=editor.core.provedor_tiles_satelite --cov=editor.core.provedor_tiles_satelite_fake --cov=editor.views.dialogos.dialogo_fonte_satelite --cov=editor.views.canvas_geografico_navegacao --cov=editor.views.widget_editor_navegacao --cov=editor.views.dialogos.dialogo_wizard_integracao_gpx --cov-report=term-missing`

## Workflow follow-up

- Sincronizar a delta spec em `openspec/specs/editor-navegacao-pico/spec.md` e arquivar a mudança `aprimorar-satelite-bing-esri-nitidez-e-cache`.
- Realizar `git commit -s` e `git push` no repositório `aresta_db`.
