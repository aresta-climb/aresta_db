# Design

## Context

Conforme detalhado em `proposal.md`, a implementação inicial da camada `Satélite Online` na aba `Navegação` (`editor/core/provedor_tiles_satelite.py` e `editor/views/canvas_geografico_navegacao.py`) sofria de duas barreiras:
1. **Qualidade visual degradada**: `CanvasGeograficoNavegacao` requisitava tiles em nível fixo `ZOOM_SATELITE_PADRAO = 16` (`~2,24 m/px`) sobre todo o envelope da base OSM (`~4 km × 4 km`, truncado em `64` tiles), escalonava `QGraphicsPixmapItem` sem `SmoothTransformation` (*nearest-neighbor*), aplicava `setOpacity(0.88)` sobre fundo claro `#f4f6f8` e desenhava polígonos `MATA_VEGETACAO` por cima da imagem.
2. **Fricção de cadastro e restrições de sandbox**: o fluxo *BYOK* obrigava criar conta no portal Microsoft Azure para obter uma `Primary Key`. Além disso, o empacotamento Linux Flathub (`com.arestaclimb.Editor.yaml`) expõe apenas `--share=network` (sem `--filesystem=host`), tornando URLs `http://` e `https://` a única interface uniforme entre Windows Store (`MSIX`), macOS (`DMG`) e Linux (`Flatpak`), inclusive para ortomosaicos locais de drone servidos via `http://127.0.0.1`.

## Goals / Non-Goals

**Goals:**
- Entregar imagens sub-métricas pré-integradas de fábrica via `Esri World Imagery` (`https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}`) com ativação em 1 clique e atribuição visível em conformidade com os termos da Esri.
- Implementar motor *Slippy Map* reativo ao *viewport* (`z = 10..23`) com orçamento de UI `< 8ms` (`60fps`), poda automática em *Quadtree* para quadrantes sem dados (`HTTP 404/204` ou tile *placeholder* `"Map data not yet available"`) e *overzoom* bilinear suave sobre o ancestral mais profundo em cache.
- Permitir configurar opcionalmente qualquer URL `http://` ou `https://` (`{z}`, `{x}`, `{y}`, `{tms_y}`) em `QSettings` local, com pré-preenchimento e restauração em 1 clique para o padrão Esri.

**Non-Goals:**
- Introduzir proxies em nuvem (`Cloudflare Worker`) ou contas com chave de API comercial embarcada.
- Ler pastas arbitrárias do sistema de arquivos via `file://` fora de portais XDG do Flatpak.
- Persistir tiles de satélite em disco ou nos arquivos `database/` e `.binarypb` dos croquis.

## Decisions

### 1. Provedor Padrão Esri World Imagery + Placeholders `{z}`, `{x}`, `{y}`, `{tms_y}` Estritamente HTTP/HTTPS

**Decisão:**
Em `editor/core/provedor_tiles_satelite.py`, remover integralmente `CHAVE_QSETTINGS_API_KEY` e os métodos de credencial individual, definindo como constante canônica:
- `TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"`
- `ATRIBUICAO_PADRAO_ESRI = "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community"`

Quando `CHAVE_QSETTINGS_TEMPLATE_URL` estiver vazia (ou igual ao padrão), `ProvedorTilesSatelite` utiliza `TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY` e retorna `ATRIBUICAO_PADRAO_ESRI` em `obter_texto_atribuicao()`. Quando o usuário salvar uma URL customizada, `definir_template_url_customizado(url)` valida que a string começa com `http://` ou `https://` e contém `{z}`, `{x}` e (`{y}` ou `{tms_y}`), calculando `tms_y = (1 << zoom) - 1 - y` em `construir_url_tile` e gerando atribuição limpa ` Satélite: <host>` para hosts externos.

**Alternativas consideradas:**
- *Proxy via Cloudflare Worker + ArcGIS Location Platform API Key*: Descartado por adicionar infraestrutura externa desnecessária para o volume pontual de curadoria desktop (Princípio VI do `AGENTS.md`).
- *Suporte a caminhos locais `file://`*: Descartado porque o sandbox Flatpak no Linux bloqueia leitura arbitrária fora de portais nativos, enquanto `http://127.0.0.1:<porta>/{z}/{x}/{y}.png` funciona identicamente nos 3 sistemas operacionais.

---

### 2. Poda e Fallback Automático em *Quadtree* até `z = 23` + Detecção de Tile *Placeholder*

**Decisão:**
```mermaid
flowchart TD
    Req["Canvas solicita (z, x, y) visível no viewport (10 <= z <= 23)"] --> AncSemDados{"Existe ancestral em _tiles_sem_dados?"}
    AncSemDados -->|"Sim"| Poda["Não dispara HTTP; renderiza ancestral mais profundo em _cache_lru com SmoothTransformation"]
    AncSemDados -->|"Não"| CacheHit{"(z, x, y) está em _cache_lru?"}
    CacheHit -->|"Sim"| DesenhaExato["Renderiza tile (z, x, y) nítido"]
    CacheHit -->|"Não"| FallbackTemp["Renderiza ancestral em _cache_lru (se houver) + dispara worker assíncrono"]
    FallbackTemp --> Resp{"Resposta HTTP do worker"}
    Resp -->|"Imagem válida com conteúdo real"| SalvaCache["Grava em _cache_lru e emite tile_carregado"]
    Resp -->|"HTTP 404 / 204 ou Placeholder 'Map data not yet available'"| MarcaTeto["Registra (z, x, y) em _tiles_sem_dados e emite tile_indisponivel"]
```

Detalhes determinísticos do mecanismo:
1. **Cálculo dinâmico do zoom alvo (`calcular_zoom_satelite_viewport`)**: A partir de metros-por-pixel na tela (`metros_por_pixel_cena / (escala_view * device_pixel_ratio)`), calcula $z = \text{round}\left(\log_2\left(\frac{40\,075\,016{,}686 \cdot \cos(\varphi_0)}{256 \cdot \text{m\_por\_px}}\right)\right)$ limitado ao intervalo `[10, 23]`.
2. **Detecção do *placeholder* `"Map data not yet available"` da Esri (`eh_tile_placeholder_sem_dados`)**: Em áreas rurais onde o acervo aéreo encerra em `z = 18` ou `19`, o ArcGIS MapServer responde `HTTP 200 OK` com um tile `256×256` cinza monocromático (`~2,5 KB`, fundo uniforme cinza claro `#CCCCCC`/`#E0E0E0` com letras escuras finas e saturação cromática nula $|R-G| + |G-B| == 0$ em `>= 99,5%` dos pixels e desvio padrão espacial concentrado no fundo chapado). O verificador puro inspeciona a imagem decodificada via `Pillow` na própria worker thread (`< 0,3 ms`): tiles com `>= 99,5%` de pixels estritamente acromáticos e `>= 85%` de pixels idênticos ao tom cinza de fundo dominante (ou respostas `HTTP 404` / `HTTP 204`) são classificados como `sem_dados` sem confundir com rocha real ou sombra de mata (que possuem ruído de sensor JPEG e variação tonal contínua).
3. **Poda em *Quadtree* e busca de ancestral**: `_tiles_sem_dados: set[tuple[int, int, int]]` armazena coordenadas sem cobertura nativa. `possui_ancestral_sem_dados(z, x, y)` verifica em $O(z)$ se algum `(z_anc, x >> d, y >> d)` (incluindo o próprio tile) já bateu no teto, evitando qualquer requisição de rede nos filhos `z + 1..23`. `obter_melhor_tile_ou_ancestral_em_cache(z, x, y)` retorna `(z_enc, x_enc, y_enc, bytes_img)` subindo `d = 0, 1, ..., z - 10` para que o canvas recorte/posicione exatamente o tile pai sob os vetores sem lacunas visuais.

**Alternativas consideradas:**
- *Exigir configuração manual de `max_zoom` pelo usuário*: Rejeitado porque a cobertura da Esri varia entre `z = 17` e `z = 20` conforme o município e ortomosaicos de drone chegam a `z = 22..23`; a detecção automática entrega a máxima nitidez disponível em qualquer ponto sem intervenção humana.

---

### 3. Atualização Incremental da Camada `Z = -50` (`60fps`), Contraste e Rodapé de Atribuição

**Decisão:**
1. **Camada gráfica dedicada no `CanvasGeograficoNavegacao`**: Em vez de chamar `reconstruir_cena()` a cada tile carregado ou evento de roda/arraste (o que recriaria milhares de segmentos de curvas de nível e feições OSM), `CanvasGeograficoNavegacao` mantém `self._itens_satelite: list[QGraphicsPixmapItem]` e o método rápido `atualizar_camada_satelite_viewport()`, acionado em `reconstruir_cena()`, `wheelEvent`, *pan* (`mouseMoveEvent`), `resizeEvent`, `centralizar_em_e7`, `enquadrar_tudo` e nos sinais `tile_carregado` / `tile_indisponivel`.
2. **Qualidade de pintura e contraste**:
   - Cada `QGraphicsPixmapItem` usa `Qt.TransformationMode.SmoothTransformation` (interpolação bilinear suave) e `opacity = 1.0` (sem lavar sombras), ativando também `QPainter.RenderHint.SmoothPixmapTransform` na view.
   - Em `_desenhar_base_vetorial`, quando `self.exibir_camada_satelite` está ativo, os polígonos translúcidos `MATA_VEGETACAO` são omitidos para não criar véu esverdeado/leitoso sobre a fotografia real, preservando intactos os polígonos de `AGUA`, curvas de nível e vias/hidrografia lineares.
3. **Rodapé discreto de atribuição na *viewport***: Um `QLabel` filho direto de `self.viewport()` posicionado no canto inferior esquerdo (`rotulo_atribuicao_satelite`, com `WA_TransparentForMouseEvents` para jamais interceptar cliques ou arrastes no mapa) fica visível sempre que `exibir_camada_satelite` está ativo, exibindo `provedor.obter_texto_atribuicao()`.
4. **Substituição limpa do diálogo (`DialogoConfigurarFonteSatelite`)**: Remove `editor/views/dialogos/dialogo_chave_satelite.py` (+ `_test.py`) e cria `editor/views/dialogos/dialogo_fonte_satelite.py` (+ `_test.py`), acionado pelo botão discreto `⚙` ao lado de `Satélite Online` na `WidgetEditorNavegacao`.

## Risks / Trade-offs

- **[Falso positivo na detecção de tile placeholder em imagens P&B sintéticas ou ortofotos monocromáticas]** → Mitigação: A assinatura do *placeholder* exige simultaneamente ser estritamente acromática E ter `>= 85%` dos pixels cravados em um único valor exato de cinza chapado (`fundo sintético de texto`), condição impossível em fotografias reais de sensor óptico (mesmo pancromáticas), além de cobrir ambos os casos em testes unitários dedicados.
- **[Excesso de tiles solicitados se a janela estiver muito afastada num monitor 4K]** → Mitigação: Limitar a grade visível por atualização a no máximo `64` tiles reduzindo automaticamente `z_alvo` em 1 nível caso o retângulo visível exceda `64` células naquele zoom.

## Migration Plan

1. Remover `CHAVE_QSETTINGS_API_KEY` (limpando eventual chave residual legada em `QSettings` ao inicializar ou restaurar padrão) e substituir `dialogo_chave_satelite.py` por `dialogo_fonte_satelite.py` na mesma mudança atômica (Princípio VIII — Corte Limpo).
2. Atualizar `ProvedorTilesSatelite`, `ProvedorTilesSateliteFake`, `CanvasGeograficoNavegacao`, `WidgetEditorNavegacao`, `DialogoWizardIntegracaoGpx`, testes espelhados 1:1 e `editor/views/README.md`.
3. **Rollback**: Reverter o commit restaura o provedor anterior sem impacto em nenhum arquivo de dados (`database/` ou Protobufs permanecem inalterados).
