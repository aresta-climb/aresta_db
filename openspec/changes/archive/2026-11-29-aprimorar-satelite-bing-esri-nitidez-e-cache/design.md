# Design

## Context

Conforme descrito em `proposal.md`, a validação visual no Complexo Pedra Grande expôs três gargalos empíricos:
1. **Diferenças regionais de acervo**: o mosaico atual da Esri na Serra da Calçada emenda uma faixa seca (`set/2025`, até `z = 19`) com uma faixa chuvosa (`dez/2024`, até `z = 18`) sobre a falésia, enquanto o endpoint QuadKey público do `Bing Aerial` (`https://ecn.t0.tiles.virtualearth.net/tiles/a{q}.jpeg?g=14500`) entrega cobertura contínua até `z = 19` e destaca blocos de pedra na mata sem exigir conta Azure.
2. **Nitidez e linhas de grade**: o teto anterior de `64` tiles rebaixava janelas amplas/HiDPI de `z = 18` (`~130` tiles) para `z = 17` (`35` tiles); o `round(z_continuo)` esticava JPEGs até `1,41×` antes de pedir `z + 1`; e o arredondamento `E7` somado ao *antialiasing* de borda dos `QGraphicsPixmapItem` deixava vazar o fundo `#f4f6f8` como uma grade branca de `1 px`.
3. **Assinatura real dos tiles sem dados**: no Esri (`z = 20`, `2.521 bytes`), `95,5%` da imagem é cinza chapado, mas há `57` pixels vermelhos (`0,08%`) num ponto sobre o texto; já no Bing (`z = 20`, `1.033 bytes`, modo `P`), o `no-tile` é bege uniforme (`96,1%` chapado, porém `G != B`). Ambos compartilham uma invariante exata: **`>= 85%` dos pixels concentrados numa janela de `3` níveis simultaneamente nos 3 canais `R`, `G` e `B`**.

## Goals / Non-Goals

**Goals:**
- Adotar `Bing Aerial` via QuadKey `{q}` como padrão de fábrica, oferecendo seletor rápido no diálogo `⚙` entre `Bing Aerial`, `Esri World Imagery` e `URL Customizada (HTTP/HTTPS)`.
- Eliminar 100% da grade branca entre tiles, elevar o orçamento de *viewport* para `256` tiles e aplicar *supersampling* (`ceil(z_continuo - 0.15)`).
- Garantir detecção universal de tiles sem dados em ambos os provedores e manter cache amplo de sessão (`4.096` tiles em RAM + `512` `QPixmap`s) com reuso de filhos (`z + 1` / `z + 2`) no *unzoom* curto sem rede.

**Non-Goals:**
- Embutir endpoints não-oficiais de terceiros fora dos presets `Bing` e `Esri` (mantendo o campo `URL Customizada` livre para configuração local em `QSettings`, no mesmo modelo do QGIS).
- Persistir cache de tiles em disco entre sessões.

## Decisions

### 1. Presets Pré-Integrados (`Bing Aerial` Padrão + `Esri World Imagery`) e Suporte a QuadKey `{q}`

**Decisão:**
| Preset | Identificador / Condição | Template HTTP/HTTPS | Atribuição no Rodapé |
| :--- | :--- | :--- | :--- |
| **Bing Aerial (Padrão)** | Vazio em `QSettings` ou igual a `TEMPLATE_PADRAO_BING_AERIAL` | `https://ecn.t0.tiles.virtualearth.net/tiles/a{q}.jpeg?g=14500` | `© Microsoft Bing Maps — Imagens: Maxar, Earthstar Geographics` |
| **Esri World Imagery** | Igual a `TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY` | `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}` | `Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community` |
| **URL Customizada** | Qualquer outra URL `http://` ou `https://` válida | Aceita `{q}` **ou** (`{z}` + `{x}` + `{y}`/`{tms_y}`) | `Fonte de tiles: <host>` |

`xyz_para_quadkey(zoom, x, y)` converte `(x, y)` bit a bit do nível mais significativo ao menos significativo em uma string base-4 de comprimento `zoom` (`""` se `zoom <= 0`). No `DialogoConfigurarFonteSatelite`, `combo_provedor` sincroniza bidirecionalmente com `campo_url`, mantendo `campo_url` visível para transparência da origem.

**Alternativas consideradas:**
- *Integrar Apple Maps*: Descartado pois `sat-cdn.apple-mapkit.com` exige `accessKey` efêmera interna e *Web Snapshots* estampa marca d'água em cada bloco individual.

---

### 2. Detector Universal de Cartões *Placeholder* (`eh_tile_placeholder_sem_dados`)

**Decisão:**
Após rejeitar payloads vazios, corrompidos ou `100%` transparentes (`alpha == 0`), converter a imagem para `RGB` e avaliar os histogramas independentes dos 3 canais `R`, `G` e `B`:
- Para cada canal $c \in \{R, G, B\}$, calcula $\text{pico}_c = \max_{0 \le i \le 253} (h_c[i] + h_c[i+1] + h_c[i+2]) / N_{\text{pixels}}$.
- Se $\text{pico}_R \ge 0{,}85 \land \text{pico}_G \ge 0{,}85 \land \text{pico}_B \ge 0{,}85$, classifica determinística e instantaneamente (`~0,03 ms`) como tile *placeholder* sem dados!
- Essa regra captura simultaneamente o cinza da Esri com ponto vermelho (`pico = 0,955`), o bege indexado do Bing (`pico = 0,961`) e cartões sólidos brancos/pretos/cinzas de servidores TMS customizados, enquanto fotos aéreas reais exibem dispersão textural natural (`pico ~ 0,04..0,25`).

---

### 3. Nitidez por *Supersampling*, Fim das Linhas Brancas, Cache de `QPixmap` e Reuso no *Unzoom*

**Decisão:**
```mermaid
flowchart TD
    VP["Viewport atual (até 256 tiles, z = ceil(z_cont - 0.15))"] --> Exato{"Tile (z, x, y) em _cache_lru?"}
    Exato -->|"Sim"| Pix["Obtém QPixmap do _cache_pixmaps (sem re-decodificar JPEG)"]
    Exato -->|"Não"| Desc{"Todos os 4 filhos (z+1) ou 16 netos (z+2) estão em _cache_lru?"}
    Desc -->|"Sim (Unzoom curto)"| CompDesc["Desenha os filhos/netos reduzidos (0 requisições HTTP)"]
    Desc -->|"Não"| Anc["Desenha melhor ancestral (z-1..10) em _cache_lru + requisita (z, x, y) se não podado"]
```

1. **Supersampling e orçamento de `256` tiles**: `calcular_zoom_satelite_viewport` aplica `math.ceil(z_continuo - 0.15)` limitado a `[10, 23]` e `MAX_TILES_VIEWPORT_SATELITE = 256`, impedindo rebaixamento prematuro em monitores QHD/4K/HiDPI.
2. **Projeção `float64` contínua + sobreposição anti-fresta (`1 px` de tela)**: `graus_para_cena(lat_graus, lon_graus)` projeta diretamente de `float` sem quantizar para `E7`, e `_adicionar_item_tile_satelite` estende `larg` e `alt` em `folga_cena = 1.0 / escala_view` nas bordas direita/inferior para eliminar qualquer *bleed* de *antialiasing* do fundo `#f4f6f8` entre tiles adjacentes.
3. **Cache amplo de sessão (`4.096` tiles) + cache de `QPixmap` (`512` entradas) + `obter_descendentes_completos_em_cache`**:
   - `ProvedorTilesSatelite` retém até `4.096` tiles comprimidos (`~50 MB` RAM) durante toda a sessão.
   - `obter_descendentes_completos_em_cache(z, x, y, max_delta_zoom=2)` verifica em $O(1)$ (`4` chaves para `z + 1`, `16` chaves para `z + 2`) se a sub-grade inteira de maior resolução já foi baixada; em caso positivo, retorna esses descendentes para o canvas reduzi-los suavemente sem disparar rede.
   - `CanvasGeograficoNavegacao` mantém `_cache_pixmaps_satelite` (`OrderedDict` de `512` `QPixmap`s indexado por `(template_url, z, x, y)`), zerando o custo de CPU de `loadFromData` em *pan*, *unzoom* e *rezoom*.

## Risks / Trade-offs

- **[Consumo de RAM ao explorar múltiplos picos na mesma sessão]** → Mitigação: `4.096` tiles JPEGs somam apenas `~50 MB` e o cache de `QPixmap` é limitado estritamente a `512` entradas (`256×256×4B × 512 ≈ 128 MB` de teto máximo absoluto após horas de uso), ambos com evicção LRU determinística.
