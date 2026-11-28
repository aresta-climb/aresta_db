# Design

## Context

Conforme estabelecido em `proposal.md`, o ecossistema Aresta precisa consolidar na base de dados (`aresta_db`) e nos contratos canônicos (`aresta_api/proto/croqui.proto`) um grafo topológico único de navegação offline por pico antes da implementação da interface móvel no `aresta_app` (Fase 2).

A inspeção empírica dos `16` arquivos `.gpx` reais do Complexo Pedra Grande em Igarapé (`database/br_mg_igarape_pedra_grande/trilhas`, somando `4.030` pontos, `13,78 km` brutos e `90` waypoints) e do código atual do Editor Aresta evidenciou condicionantes concretas que moldam este design:
1. **Zero uso dos campos legados no cliente móvel**: `Setor.localizacao_estacionamento`, `Setor.localizacao_escalada`, `Setor.trilhas`, `Grupo.localizacao_estacionamento` e `Grupo.localizacao_escalada` possuem `0` referências em `aresta_app`, permitindo corte limpo imediato (`reserved` no Protobuf) via migração `0006`.
2. **Anomalias reais de gravações GPX comunitárias (Wikiloc)**:
   - Arquivos duplicados exatos (`SHA-256` idêntico);
   - Gravações em "teia de aranha" com até `83%` de auto-sobreposição (*auto-retracing* a `180°` ao entrar em ramais de boulders e voltar ao tronco) e nuvens de parada (`30+` pontos num raio de `5m`);
   - Mesma trilha gravada em sentidos opostos com desvio lateral mediano entre `1,9 m` e `4,8 m`;
   - Trilhas válidas sem nenhum waypoint (`7` de `16` arquivos) e circuitos fechados reais (*loops* e descidas de cume/rapel);
   - Waypoints repetidos em múltiplos GPXs com textos distintos num raio `<= 3,5 m`, `88/90` waypoints reais colados à malha total (`<= 2,5 m`) e `2` waypoints avulsos distantes (`2,1 km` e `3,3 km`), além de cotas `<ele>` inconsistentes (`0.0m` ou `±27m` de deriva barométrica).
3. **Ativos arquiteturais já existentes no `aresta_db`**: `scripts/gerar_malha_estrada_lib.py` já implementa failover Overpass e descompressão em streaming, e `editor/core/topologia_trajeto.py` já oferece projeção ortogonal, *snap* e fatiamento para `LinhaTrajeto`, podendo ambos ser promovidos a bibliotecas compartilhadas (`Library-First`, TDD 1:1 com Fakes determinísticos conforme `AGENTS.md`).

## Goals / Non-Goals

**Goals:**
- Modelar em `croqui.proto` um grafo topológico compacto por `Pico` (`MapaNavegacaoPico`) livre de `uid`s internos supérfluos, mantendo `mapa_navegacao.yaml` legível no Git e `compilado.binarypb` enxuto (`~45–90 KB` por pico com curvas de `10m`/`50m` + vetores OSM + trilhas pré-computadas).
- Centralizar a comunicação HTTP geoespacial em streaming (`Overpass` + `AWS Terrarium z=14`) em biblioteca compartilhada com Fakes determinísticos 1:1, eliminando duplicação com `gerar_malha_estrada_lib.py`.
- Prover a aba `Navegação` e o Wizard de Pré-Integração (*staging*) reutilizando o mesmo motor de canvas PySide6 e estendendo o *snap* magnético também aos POIs discretos do Editor de Mapas de parede, com `100%` das mutações em `QUndoCommand` e exposição integral no MCP.
- Produzir e validar o grafo completo de Igarapé (`br_mg_igarape_pedra_grande`) como prova de conceito de ponta a ponta.

**Non-Goals:**
- Implementar a tela de navegação GPS/bússola ou roteamento em tempo real no aplicativo Flutter `aresta_app` (escopo exclusivo da Fase 2).
- Suportar ingestão ou geração de pirâmides de tiles de ortomosaicos de drone (`GeoTIFF` / `PMTiles`), postergado para evolução futura.
- Implementar navegação veicular urbana/rodoviária passo-a-passo (delega-se a abertura dos `EstacionamentoPico` para apps externos como Google Maps/Waze).
- Embarcar chaves globais de APIs comerciais de satélite ou persistir tiles raster de satélite no repositório `aresta_db` ou em `.binarypb`.

## Decisions

### 1. Modelagem Protobuf em `Pico.mapa_navegacao` sem `uid`s Internos e com Deltas `E7`

**Decisão:**
Adicionar `ArquivoMapaNavegacao mapa_navegacao = 16` em `Pico` (`ONEOF_CONTEUDO`), separando os dados curados editáveis da camada base pré-computada:

```mermaid
flowchart TD
    Pico["Pico (croqui.proto)"] --> ArqNav["ArquivoMapaNavegacao\ncaminho: mapa_navegacao.yaml | conteudo: MapaNavegacaoPico"]
    ArqNav --> Grafo["Dados Curados (visíveis no YAML e MCP)\n• repeated TrechoNavegacao\n• repeated EstacionamentoPico\n• repeated PontoDestinoEscalada (alvo_uid)\n• repeated MarcoNavegacao (c/ variantes_conflito)"]
    ArqNav --> Base["Camada Pré-computada (INVISIVEL na UI/MCP)\n• BaseContextoVetorial (ArquivoBaseVetorial: base_navegacao.yaml)\n• Feições OSM + Curvas SRTM 10m/50m em deltas packed sint32"]
```

Estrutura essencial das mensagens em `croqui.proto`:

| Mensagem | Campos-Chave | Racional Técnico |
| :--- | :--- | :--- |
| `TrechoNavegacao` | `modalidade` (`ESTRADA_PAVIMENTADA`, `ESTRADA_TERRA`, `ESTRADA_4X4`, `TRILHA_FACIL`, `TRILHA_INGREME`, `TREPA_PEDRA_CABO`, `RAPEL`), `sentido` (`BIDIRECIONAL`, `APENAS_ORIGEM_DESTINO`), `repeated Coordenada pontos`, `bool ocultar_exportacao_osm`, `PrecomputadosTrecho precomputados` (`INVISIVEL`) | **Zero `uid`**. A topologia de grafo emerge da igualdade exata do par inteiro `(latitude_e7, longitude_e7)` (grade de `1,1 cm` livre de erro de ponto flutuante) nas extremidades `pontos[0]` e `pontos[-1]`. |
| `PrecomputadosTrecho` | `extensao_metros`, `subida_ida_metros`, `descida_ida_metros`, `duracao_ida_segundos`, `duracao_volta_segundos`, `repeated sint32 cotas_metros` (`INVISIVEL`) | Subir uma encosta leva até o dobro do tempo de descê-la. A função de Tobler $v(S) = 6 \cdot e^{-3{,}5 \cdot |S + 0{,}05|}$ (com fator redutor para `TREPA_PEDRA_CABO`) é integrada nos dois sentidos sobre as cotas SRTM `z=14`. |
| `EstacionamentoPico` | `nome`, `Coordenada localizacao`, `TipoAcessoVeiculo.Enum tipo_veiculo` (`PASSEIO`, `ALTO`, `QUATRO_POR_QUATRO`), `url_google_maps`, `descricao` | Origens canônicas de caminhada e destinos para abertura externa de rota de carro. |
| `PontoDestinoEscalada` | `alvo_uid` (`Grupo`, `Setor` ou `Escalada`), `Coordenada localizacao`, `repeated Coordenada poligono_area` | Reutiliza exclusivamente o NanoID `14c` já existente da entidade do catálogo (`alvo_uid`), sem criar novos `uid`s. |
| `MarcoNavegacao` | `Coordenada localizacao`, `TipoMarco.Enum tipo` (`ORIENTACAO_BIFURCACAO`, `ANCORAGEM_RAPEL`, `TRECHO_TECNICO`, `PORTEIRA`, `AGUA`, `PERIGO`, `SINAL_CELULAR`), `titulo`, `descricao`, `caminho_foto` (`IMAGEM` WebP), `repeated VarianteConflitoWaypoint variantes_conflito` | Pode residir sobre uma bifurcação ou no meio de um trecho sem obrigar a fatiar arestas retas. Enquanto `variantes_conflito` não estiver vazio, o ponto é sinalizado como pendente de revisão. |
| `BaseContextoVetorial` | `CaixaGeografica envelope`, `int32 versao`, `repeated FeicaoLinearCompacta feicoes_lineares`, `repeated PoligonoCompacto poligonos`, `repeated CurvaNivelCompacta curvas_nivel` (`INVISIVEL`) | Armazena `lat_inicial_e7, lon_inicial_e7` seguidos de `repeated sint32 deltas_lat_lon_e7` (`packed`), reduzindo ~`75%` do tamanho binário via codificação ZigZag varint do Protobuf. No disco do `aresta_db`, persiste em arquivo separado `base_navegacao.yaml` via `ONEOF_CONTEUDO` para não poluir `mapa_navegacao.yaml` em revisões Git e permitir compilação 100% offline no CI. |

**Alternativas consideradas:**
- *Atribuir NanoIDs a nós e arestas (`NoNavegacao.uid`, `Trecho.uid`)*: Rejeitado por poluir o índice global de `UID`s com artefatos puramente geométricos e dificultar operações de fatiamento/fusão. Coordenadas inteiras `E7` idênticas resolvem a adjacência em `O(N)` em `< 0,1 ms`.
- *Confiar na tag `<ele>` dos arquivos `.gpx`*: Rejeitado porque os GPXs reais de Igarapé exibem erros de `0.0m` e variações barométricas de `27m` no mesmo ponto. Todas as cotas vêm da superfície única contínua `AWS Terrarium z=14`.

---

### 2. Pipeline Determinístico de Deduplicação e Costura de GPXs

**Decisão:**
Implementar um motor puro `deduplicador_gpx.py` (sem dependência de Qt) operando em coordenadas métricas locais planares `(x_m, y_m)` centradas no pico, executado identicamente tanto para um lote inicial de múltiplos `.gpx` quanto para adições incrementais futuras:

1. **Deduplicação por Hash e Limpeza de Paradas**: Descarta arquivos com mesmo hash `SHA-256`, colapsa janelas contíguas contidas em bola de raio `5,0 m` para seu centroide e reamostra cada polilinha em passos uniformes de `4,0 m` com vetor tangente unitário.
2. **Ordenação Determinística do Lote**: Em importações múltiplas, processa primeiro as trilhas mais curtas/diretas e por último gravações longas de exploração, maximizando a estabilidade geométrica dos troncos principais.
3. **Classificação Bidirecional `[COINCIDENTE]` vs. `[INEDITO]`**: Para cada segmento de `4,0 m`, consulta um índice espacial 2D dos segmentos já aceitos no grafo (incluindo segmentos anteriores da **própria** caminhada a `>= 8` passos de distância no índice, capturando idas e voltas no mesmo GPX). Se houver segmento a distância perpendicular `<= 10,0 m` com $|\cos\theta| \ge \cos(40^\circ)$ (`0°` ou `180°`), marca como `COINCIDENTE`; aplica histerese mínima de `15,0 m` para suprimir micro-bolhas paralelas de ruído GPS.
4. **Fatiamento Automático em Bifurcações e Snap de Pontas**: Nas transições `COINCIDENTE <-> INEDITO` e em extremidades livres a `<= 12,0 m` da malha:
   - Se estiver a `<= 8,0 m` de uma extremidade de trecho já existente, faz *snap* direto para aquela coordenada `E7`;
   - Caso contrário, projeta ortogonalmente sobre o trecho interceptado, fatia o trecho existente em dois na coordenada projetada `E7` e conecta o novo ramal (simplificado com Ramer-Douglas-Peucker `~1,8 m` preservando as extremidades exatas).
5. **Reconciliação de Waypoints contra a Malha Unificada**:
   - Avalia todos os `<wpt>` apenas **após** unir o grafo pré-existente com todos os novos trechos do lote;
   - Descarta automaticamente waypoints cuja menor distância até qualquer trecho da malha unificada exceda `25,0 m`;
   - Projetando os demais para o ponto/vértice mais próximo, agrupa clusters num raio `<= 12,0 m`: textos normalizados iguais são fundidos; textos divergentes geram `1` único ponto com `variantes_conflito` populado; nomes com correspondência difusa contra `Grupo`/`Setor`/`Escalada` do `CroquiModel` são pré-classificados como `PontoDestinoEscalada` com `alvo_uid`.

**Alternativas consideradas:**
- *Filtrar waypoints contra a trilha individual do próprio arquivo GPX*: Rejeitado após validar em Igarapé que `setores-boulders-e-vias-pedra-grande-2026.gpx` contém waypoints legítimos (`Setor Totem`, `Setor Igarameca`) a `350 m` da trilha daquele arquivo, porém a `0,0 m` da malha unificada do lote.

---

### 3. Arquitetura Geoespacial Compartilhada (`Overpass` + `Terrarium z=14`)

**Decisão:**
Criar o pacote `geoespacial/` na raiz do `aresta_db`:
- `transporte_http_streaming.py` (+ `_fake.py` e `_test.py`): Encapsula leitura HTTP em blocos de `64 KB`, descompressão em streaming (`zstd`, `br`, `gzip`, `deflate`), failover de espelhos, backoff curto, `ao_progresso` e `verificador_cancelamento`.
- `cliente_overpass.py`: Reutilizado por `scripts/gerar_malha_estrada_lib.py` (anéis de `4/60/150 km`) e pelo extrator local `extrator_contexto_osm.py` (caixa delimitadora dos pontos do pico + `1,8 km` de margem buscando `highway`, `waterway`, `natural`, `landuse`, `leisure`).
- `cliente_terrarium.py` + `extrator_curvas_nivel.py`: Baixa os tiles PNG `256x256` em `zoom = 14` (`s3.amazonaws.com/elevation-tiles-prod/terrarium/14/{x}/{y}.png`) cobrindo a mesma caixa expandida, decodifica `Int16`/float via `Pillow` já presente no projeto (`(R*256 + G + B/256) - 32768`), interpola bicubicamente (*Catmull-Rom*) e extrai curvas de `10m` e `50m` via *Marching Squares* + 1 passada *Chaikin*.

**Alternativas consideradas:**
- *Adicionar dependências pesadas C/C++ (`GDAL`, `Rasterio`, `Shapely`)*: Rejeitado por inflar e fragilizar o empacotamento multiplataforma do Editor (Windows MSIX, macOS DMG universal e Linux Flatpak). Toda a projeção Web Mercator, decodificação PNG (`Pillow`), *Marching Squares* e geometria 2D rodam em Python puro em dezenas de milissegundos.

---

### 4. Reuso de Canvas entre Aba `Navegação`, Wizard de *Staging*, Satélite BYOK e Editor de Mapas

**Decisão:**
```mermaid
flowchart TD
    Topo2D["editor/core/topologia_2d.py (Puro)\nSnap em nós/segmentos/POIs + Split + Merge + Seleção Caixa"] --> Mapas["WidgetEditorMapas (Parede)\nSnap magnético estendido para POIs discretos"]
    Topo2D --> CanvasGeo["CanvasGeograficoNavegacao (QGraphicsView Web Mercator)\nCamadas: Satélite Efêmero BYOK | Base OSM + Curvas | Grafo"]
    CanvasGeo --> AbaNav["PaginaNavegacao (Aba Principal)\nEdição direta no Grafo + Painel Setores/Conflitos"]
    CanvasGeo --> Wizard["DialogoWizardIntegracaoGpx (Staging)\nGrafo atual 40% opaco + Edição prévia da Proposta -> 1 CmdMacro"]
```

- **Motor único de Canvas (`CanvasGeograficoNavegacao`)**: Opera em coordenadas métricas Web Mercator escaladas. Na `PaginaNavegacao`, edita o `MapaNavegacaoPico` via `NavegacaoController` empilhando `QUndoCommand`s na pilha global. No `DialogoWizardIntegracaoGpx`, instancia o mesmo canvas sobre uma cópia em memória (*staging*) da proposta, permitindo usar a mesma Tesoura, Seleção por Retângulo + `Delete` e arraste antes de comitar tudo em um único `CmdMacro` ao clicar em `"Integrar ao Mapa"`.
- **Satélite Online Sustentável (*BYOK*)**: `ProvedorTilesSatelite` carrega assincronamente tiles `microsoft.imagery` do **Azure Maps** (acervo Bing Aerial) usando a chave pessoal salva apenas em `QSettings` local do colaborador, mantendo cache LRU em memória da sessão sem gravar nada em `database/`.

## Risks / Trade-offs

- **[Queda ou lentidão temporária de espelhos Overpass ou S3 Terrarium durante edição]** → Mitigação: `TransporteHttpStreaming` faz failover automático entre os 3 espelhos Overpass, aplica retentativa nos tiles Terrarium, suporta cancelamento cooperativo imediato na `QThread` e persiste a `BaseContextoVetorial` em `base_navegacao.yaml` no repositório, garantindo que `compilar` e o CI nunca dependam de rede externa.
- **[Regressão no Editor de Mapas de parede ao generalizar o snap magnético]** → Mitigação: Extrair primitivas geométricas puras preservando a assinatura e todos os testes existentes de `topologia_trajeto_test.py`, `widget_editor_mapas_test.py` e `jornada_rotas_integracao_test.py`, além de permitir desabilitar temporariamente o *snap* segurando `Alt`.
- **[Crescimento excessivo de arquivos YAML no Git com milhares de vértices de curvas de nível]** → Mitigação: Separar os dados curados humanos (`mapa_navegacao.yaml`, poucos KB) do cache topográfico gerado por máquina (`base_navegacao.yaml` já simplificado e quantizado em deltas `E7`), mantendo escrita condicional em `LF` que não toca o disco se os dados não mudarem.

## Migration Plan

1. Atualizar o submódulo `aresta_api` com as novas mensagens de `Pico.mapa_navegacao` em `croqui.proto`, remover `Trilha` e marcar `reserved 2, 3, 4;` em `Setor` e `reserved 6, 7;` em `Grupo`, regenerando os artefatos Python/Dart/TS.
2. Implementar `migracoes/0006_migrar_navegacao_pico.py` e executá-lo sobre toda a pasta `database/` para migrar quaisquer coordenadas/trilhas legadas existentes e atualizar `ultima_migracao: 6`.
3. Consolidar o grafo real de `database/br_mg_igarape_pedra_grande` a partir dos 16 arquivos `.gpx` + base OSM/Terrarium, resolvendo todos os conflitos de waypoints e validando a compilação (`deploy_generated.py` / `build.py`) e a nota de qualidade.
4. **Rollback**: Como os campos antigos de `Setor`/`Grupo` permanecem `reserved` no binário Protobuf e todas as mudanças ficam isoladas em `mapa_navegacao.yaml` / `base_navegacao.yaml`, reverter o commit restaura integralmente o estado anterior sem perda de compatibilidade nos clientes publicados.
