# Proposal

## Why

A camada `Satélite Online` do Editor Aresta apresentava baixa nitidez e contraste lavado na curadoria de trilhas porque buscava estaticamente tiles em `zoom = 16` (`~2,24 m/px`) sobre o envelope inteiro do pico, escalonava bitmaps por vizinho mais próximo sem interpolação suave e aplicava véu translúcido sobre o acervo Bing Aerial, além de exigir um cadastro complexo de chave pessoal no portal do Azure Maps que inviabilizava o uso por colaboradores da comunidade. Substituir o fluxo por **Esri World Imagery (Maxar)** pré-integrado de fábrica sem chave de API — aliado a carregamento dinâmico por *viewport* até `z = 23` com interpolação automática em *Quadtree*, atribuição visível e opção discreta de URL HTTP/HTTPS customizada para ortomosaicos locais de drone — entrega nitidez sub-métrica imediata em 1 clique a custo zero e compatível com os sandboxes da Microsoft Store e do Linux Flathub.

## What Changes

- **BREAKING (Corte Limpo de BYOK Azure Maps)**: Remove o fluxo de chave individual do Azure Maps (`CHAVE_QSETTINGS_API_KEY`, `DialogoConfigurarSateliteAzure` em `editor/views/dialogos/dialogo_chave_satelite.py`) e passa a utilizar de fábrica o endpoint público HTTP/HTTPS **Esri World Imagery** (`https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}`), ativando a camada imediatamente com 1 clique em `Satélite Online` na aba `Navegação` e no Wizard de pré-integração GPX.
- **Diálogo Discreto de Fonte HTTP/HTTPS Customizada (`⚙`)**: Substitui o antigo botão `🔑` por um botão discreto `⚙` que abre `DialogoConfigurarFonteSatelite` (`editor/views/dialogos/dialogo_fonte_satelite.py`), pré-preenchido com a URL oficial da Esri e permitindo informar qualquer URL `http://` ou `https://` com `{z}`, `{x}`, `{y}` ou `{tms_y}` (como `http://127.0.0.1:8000/{z}/{x}/{y}.png` para ortofotos locais de drone compatível com Flatpak/MSIX) ou restaurar o padrão da Esri em 1 clique.
- **Motor *Slippy Map* por *Viewport* até `z = 23` com Poda e *Overzoom* em *Quadtree***: Evolui `ProvedorTilesSatelite` e `CanvasGeograficoNavegacao` para calcular dinamicamente o nível de zoom ideal (`z` entre `10` e `23`, considerando escala da view e HiDPI) apenas sobre o retângulo visível do *viewport*, detectar automaticamente ausência de dados em níveis profundos (`HTTP 404/204` ou tiles *placeholder* monocromáticos `"Map data not yet available"` da Esri), podar sub-árvores sem dados para evitar requisições redundantes e exibir/interpolar suavemente (`SmoothTransformation`) o ancestral mais profundo já em cache sem piscadas brancas nem quadrados cinzas.
- **Camada Gráfica Isolada (`60fps`), Contraste Limpo e Rodapé de Atribuição**: Atualiza os tiles de satélite em sua própria camada `Z = -50` durante *pan*, *scroll* e redimensionamento sem reconstruir curvas de nível nem feições vetoriais, renderiza os tiles com opacidade `100%`, suprime o preenchimento leitoso dos polígonos `MATA_VEGETACAO` quando o satélite está visível e exibe selo discreto de atribuição (`Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community` para o provedor padrão ou crédito do host HTTP customizado) ancorado no canto inferior da *viewport*.

## Capabilities

### New Capabilities

*(Nenhuma nova capability — evolução contida integralmente em `editor-navegacao-pico`.)*

### Modified Capabilities

- `editor-navegacao-pico`: Substitui o requisito de satélite opcional por chave individual BYOK do Azure Maps pelo requisito de satélite pré-integrado Esri World Imagery com carregamento dinâmico por *viewport* até `z = 23`, detecção/interpolação automática em *Quadtree*, contraste limpo sem véu de vegetação, rodapé obrigatório de atribuição e diálogo opcional de URL HTTP/HTTPS customizada.

## Impact

- `editor/core/provedor_tiles_satelite.py`, `editor/core/provedor_tiles_satelite_fake.py` e respectivos `_test.py`: remoção de credenciais BYOK, adição de template padrão Esri (`{z}`, `{x}`, `{y}`, `{tms_y}`), validação estrita `http://`/`https://`, detecção determinística de tile *placeholder* indisponível, registro/poda de quadrantes sem dados e busca de ancestral em cache na *Quadtree*.
- `editor/views/dialogos/dialogo_chave_satelite.py` (+ `_test.py`) removido em corte limpo e substituído por `editor/views/dialogos/dialogo_fonte_satelite.py` (+ `_test.py`).
- `editor/views/canvas_geografico_navegacao.py` (+ `_test.py`): atualização incremental da camada `Z = -50` no *viewport* em `wheelEvent`, *pan* e `resizeEvent` sem reconstruir vetores, `SmoothTransformation`, opacidade `1.0`, supressão de `MATA_VEGETACAO` sob satélite e overlay de atribuição no canto inferior da *viewport*.
- `editor/views/widget_editor_navegacao.py` (+ `_test.py`), `editor/views/dialogos/dialogo_wizard_integracao_gpx.py` (+ `_test.py`) e `editor/views/README.md`: ativação direta em 1 clique, integração com `DialogoConfigurarFonteSatelite` (`⚙`) e atualização documental.
