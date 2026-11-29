# Proposal

## Why

Testes empíricos na Serra da Calçada (Complexo Pedra Grande) revelaram três problemas práticos na camada `Satélite Online`: (1) o acervo padrão `Esri World Imagery` possui costuras sazonais bruscas em certas serras brasileiras onde o acervo `Bing Aerial` é uniforme e revela melhor os blocos na mata (e vice-versa em outros picos); (2) a nitidez no Editor ficava abaixo do Leaflet e com linhas brancas quadriculadas porque o limite de `64` tiles por *viewport* rebaixava telas grandes/HiDPI de `z = 18` para `z = 17`, o `round()` esticava JPEGs antes de subir de nível e a quantização `E7` + *antialiasing* de borda vazava o fundo claro entre os tiles; e (3) em zoom alto (`z >= 20`), o cartão `"Map data not yet available"` da Esri continha `57` pixels vermelhos (`0,08%`) que escapavam do filtro estrito de zero cor, quebrando o *overzoom*. Adicionalmente, redimensionar tiles mais precisos já baixados ao reduzir o zoom e ampliar o cache de sessão elimina tráfego redundante de rede e re-decodificação de imagem.

## What Changes

- **Bing Aerial (QuadKey `{q}`) como Padrão + Seletor de Provedores (`Bing`, `Esri`, `URL Customizada`)**: Define `Bing Aerial` (`https://ecn.t0.tiles.virtualearth.net/tiles/a{q}.jpeg?g=14500`, sem chave/Azure) como provedor padrão de fábrica em `ProvedorTilesSatelite`, mantendo `Esri World Imagery` como segunda opção pré-integrada e `URL Customizada (HTTP/HTTPS)` (aceitando `{q}` ou `{z}`/`{x}`/`{y}`/`{tms_y}`) no seletor do `DialogoConfigurarFonteSatelite` (`⚙`), com atribuição dinâmica no rodapé.
- **Nitidez por *Supersampling* (`256` tiles) e Fim da Grade Branca**: Amplia o orçamento visível do *viewport* de `64` para `256` tiles, antecipa a subida de nível em zooms intermediários (`ceil(z_continuo - 0.15)`) para operar reduzindo levemente o nível mais nítido e projeta os cantos dos tiles em `float64` contínuo com sobreposição sub-pixel para eliminar as frestas brancas entre tiles.
- **Detecção Universal de Tiles Sem Dados (Esri + Bing) em Zoom Alto**: Corrige `eh_tile_placeholder_sem_dados` avaliando a concentração de fundo chapado (`>= 85%` dos pixels numa janela de `3` níveis simultaneamente nos canais `R`, `G` e `B`), capturando tanto o `"Map data not yet available"` da Esri (mesmo com artefato colorido pontual) quanto o `no-tile` bege do Bing e travando no maior zoom real disponível com interpolação suave.
- **Cache Amplo de Sessão (`4.096` tiles + `512` `QPixmap`s) e Reuso de Filhos no *Unzoom***: Amplia o cache LRU em memória para `4.096` tiles (`~50 MB`), mantém cache LRU de `512` `QPixmap`s decodificados no canvas e reutiliza automaticamente os `4` filhos (`z + 1`) ou `16` netos (`z + 2`) quando já completos em cache durante *unzoom* curto sem requisitar tiles menos precisos na rede.

## Capabilities

### New Capabilities

*(Nenhuma nova capability.)*

### Modified Capabilities

- `editor-navegacao-pico`: Atualiza o requisito da camada `Satélite Online` para definir `Bing Aerial` como padrão pré-integrado com opção `Esri World Imagery` e `URL Customizada` (`{q}`, `{z}/{x}/{y}`, `{tms_y}`), nitidez por *supersampling* sem linhas de grade, detecção robusta de teto de zoom e reuso em cache de tiles mais precisos durante *unzoom*.

## Impact

- `editor/core/provedor_tiles_satelite.py`, `editor/core/provedor_tiles_satelite_fake.py` e `_test.py`: suporte a `{q}` (`xyz_para_quadkey`), presets `Bing Aerial` (padrão) e `Esri World Imagery`, `calcular_zoom_satelite_viewport` com *supersampling*, `eh_tile_placeholder_sem_dados` por dominância de fundo nos 3 canais, cache padrão de `4.096` tiles e `obter_descendentes_completos_em_cache` (`z + 1` / `z + 2`).
- `editor/views/dialogos/dialogo_fonte_satelite.py` (+ `_test.py`): seletor `combo_provedor` (`Bing Aerial`, `Esri World Imagery`, `URL Customizada`) sincronizado com `campo_url` e restauração ao padrão Bing.
- `editor/views/canvas_geografico_navegacao.py` (+ `_test.py`), `editor/views/widget_editor_navegacao.py` (+ `_test.py`), `editor/views/dialogos/dialogo_wizard_integracao_gpx_test.py` e `editor/views/README.md`: orçamento de `256` tiles, projeção `float64` contínua sem linhas brancas, cache LRU de `512` `QPixmap`s e renderização de descendentes em cache no *unzoom*.
