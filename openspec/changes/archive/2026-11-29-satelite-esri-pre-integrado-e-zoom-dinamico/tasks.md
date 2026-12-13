# Tasks

## 1. Provedor Esri Pré-Integrado, Detecção de Placeholder e Quadtree (`editor/core`)

- [x] 1.1 Evoluir com TDD 1:1 `editor/core/provedor_tiles_satelite.py` e `editor/core/provedor_tiles_satelite_test.py` removendo credenciais BYOK (`CHAVE_QSETTINGS_API_KEY`), definindo `TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY` e `ATRIBUICAO_PADRAO_ESRI`, validando URLs customizadas estritamente `http://`/`https://` com `{z}`, `{x}`, `{y}`/`{tms_y}`, calculando `calcular_zoom_satelite_viewport` (`10..23`), detectando tiles indisponíveis (`HTTP 404/204` e *placeholder* monocromático `"Map data not yet available"`), podando quadrantes em `_tiles_sem_dados` e buscando ancestral na *Quadtree* (`obter_melhor_tile_ou_ancestral_em_cache`), verificando com `uv run pytest editor/core/provedor_tiles_satelite_test.py`
- [x] 1.2 Atualizar em paridade de contrato `editor/core/provedor_tiles_satelite_fake.py` e `editor/core/provedor_tiles_satelite_fake_test.py` para funcionar sem chave prévia, suportar URL HTTP/HTTPS customizada, atribuição, simulação determinística de teto sem dados (`tile_indisponivel` / poda de descendentes) e busca de ancestral em cache, verificando com `uv run pytest editor/core/provedor_tiles_satelite_fake_test.py`

## 2. Diálogo Discreto de Fonte HTTP/HTTPS e Corte Limpo do Diálogo Azure (`editor/views/dialogos`)

- [x] 2.1 Remover em corte limpo `editor/views/dialogos/dialogo_chave_satelite.py` e `editor/views/dialogos/dialogo_chave_satelite_test.py`, implementando com TDD 1:1 `editor/views/dialogos/dialogo_fonte_satelite.py` e `editor/views/dialogos/dialogo_fonte_satelite_test.py` (`DialogoConfigurarFonteSatelite` pré-preenchido com a URL padrão da Esri, validação `http://`/`https://` com `{z}`/`{x}`/`{y}` ou `{tms_y}` e botão de restaurar padrão Esri sem uso de `monkeypatch`), verificando com `uv run pytest editor/views/dialogos/dialogo_fonte_satelite_test.py`

## 3. Canvas Slippy Map 60fps, Contraste Limpo, Atribuição e Integração na Aba Navegação (`editor/views`)

- [x] 3.1 Atualizar com TDD 1:1 `editor/views/canvas_geografico_navegacao.py` e `editor/views/canvas_geografico_navegacao_test.py` para manter camada dedicada `Z = -50` atualizada incrementalmente pelo *viewport* visível (`wheelEvent`, *pan*, `resizeEvent`, `enquadrar_tudo`, `tile_carregado` e `tile_indisponivel`) sem reconstruir curvas/vetores, aplicando `SmoothTransformation`, opacidade `1.0`, *overzoom* automático sobre o ancestral em cache até `z = 23`, supressão de `MATA_VEGETACAO` quando o satélite estiver ativo e `QLabel` de atribuição ancorado no canto inferior da *viewport*, verificando com `uv run pytest editor/views/canvas_geografico_navegacao_test.py`
- [x] 3.2 Atualizar com TDD 1:1 `editor/views/widget_editor_navegacao.py`, `editor/views/widget_editor_navegacao_test.py`, `editor/views/dialogos/dialogo_wizard_integracao_gpx_test.py` e `editor/views/README.md` para ativar `Satélite Online` imediatamente em 1 clique, trocar o botão `🔑` pelo botão discreto `⚙` (`configurar_fonte_satelite`), eliminar `monkeypatch` legado nos testes da aba e documentar o novo diálogo e fluxo Esri, verificando com `uv run pytest editor/views/widget_editor_navegacao_test.py editor/views/dialogos/dialogo_wizard_integracao_gpx_test.py`

## 4. Verificação Integrada de Cobertura 100%, Tipagem e Linter

- [x] 4.1 Executar a bateria integrada de testes com cobertura 100% nos módulos alterados, checagem estática `mypy` e `ruff check`, verificando saída limpa em `uv run pytest --cov=editor.core.provedor_tiles_satelite --cov=editor.core.provedor_tiles_satelite_fake --cov=editor.views.dialogos.dialogo_fonte_satelite --cov=editor.views.canvas_geografico_navegacao --cov=editor.views.widget_editor_navegacao --cov=editor.views.dialogos.dialogo_wizard_integracao_gpx --cov-report=term-missing` e `uv run ruff check` / `uv run mypy`

## Workflow follow-up

- Sincronizar a delta spec em `openspec/specs/editor-navegacao-pico/spec.md` e arquivar a mudança `satelite-esri-pre-integrado-e-zoom-dinamico`.
- Realizar `git commit` e `git push` no repositório `aresta_db`.
