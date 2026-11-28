# clientes-geoespaciais-compartilhados Specification

## Purpose

Centraliza o transporte HTTP em streaming resiliente e os clientes geoespaciais compartilhados (`Overpass API` para OpenStreetMap e `AWS Open Data Terrarium` para elevação NASA SRTM `30m`), atendendo de forma unificada tanto o pipeline de malha rodoviária regional quanto a extração vetorial e topográfica local dos picos.

## Requirements

### Requirement: Transporte HTTP em Streaming com Failover, Descompressão e Cancelamento
O módulo geoespacial compartilhado MUST fornecer um transporte HTTP em blocos (*streaming*) com suporte nativo a `Content-Encoding` (`zstd`, `br`, `gzip`, `deflate` e `identity`), failover automático entre múltiplos endpoints configurados diante de timeout ou `HTTP 429/5xx`, emissão contínua de progresso (mensagem, bytes/MB e percentual) e verificação de cancelamento cooperativo entre blocos.

#### Scenario: Failover transparente entre espelhos em erro transitório
- **WHEN** o endpoint primário falha por timeout ou retorna status `HTTP 429`, `502`, `503` ou `504`
- **THEN** o transporte notifica o evento no callback de progresso e reexecuta automaticamente a requisição no próximo espelho configurado até obter sucesso ou esgotar a lista

#### Scenario: Interrupção imediata por cancelamento cooperativo durante download em blocos
- **WHEN** `verificador_cancelamento` retorna `True` no meio da recepção em streaming de qualquer payload geoespacial
- **THEN** o transporte aborta a leitura imediatamente sem bloquear a thread chamadora, executa eventual rotina de limpeza do provedor e levanta exceção específica de operação cancelada

### Requirement: Extração Vetorial Local do OpenStreetMap no Envelope da Malha
O cliente compartilhado do OpenStreetMap SHALL consultar a Overpass API sobre a caixa delimitadora de todos os pontos do pico expandida por margem configurável (padrão `1,8 km` para cada lado), extraindo hidrografia (`waterway`), massas d'água, coberturas naturais/rochosas (`natural=cliff`, `bare_rock`, `wood`), limites de parques e vias/trilhas (`highway`) com coordenadas convertidas para `E7`.

#### Scenario: Extração de feições locais OSM com margem ao redor das trilhas
- **WHEN** a sincronização da base vetorial é solicitada para um pico contendo trilhas e estacionamentos
- **THEN** o cliente calcula o envelope geográfico acrescido da margem configurada, baixa e descomprime os elementos OSM via transporte compartilhado e retorna as feições categorizadas em coordenadas `E7`

### Requirement: Coleta de Tiles AWS Terrarium z=14 e Extração de Curvas de Nível Finas
O cliente compartilhado de altimetria SHALL baixar os tiles PNG `256x256` em `zoom = 14` do `AWS Open Data Terrarium` cobrindo o envelope do pico com progresso tile a tile e cancelamento cooperativo, decodificar a elevação real `SRTM 30m` pela fórmula `(R * 256 + G + B / 256) - 32768`, oferecer amostragem contínua bicúbica (*Catmull-Rom*) e extrair isolinhas topográficas suaves de `10m` (secundárias) e `50m` (mestras) via *Marching Squares* e suavização *Chaikin*.

#### Scenario: Extração determinística de isolinhas de 10m e 50m sem degraus de grade
- **WHEN** os tiles Terrarium `z=14` de uma região montanhosa (ex.: `950m` a `1.430m`) são processados pelo extrator topográfico
- **THEN** o sistema decodifica a malha contínua de cotas, gera polilinhas suavizadas para múltiplos de `10m` classificando múltiplos de `50m` como curvas mestras e disponibiliza o amostrador para cálculo de perfil altimétrico das trilhas

### Requirement: Bibliotecas Fake Determinísticas para Fronteiras Geoespaciais
Todo acesso externo à Overpass API e ao AWS Terrarium MUST possuir implementações `test-only` determinísticas em memória (`*_fake.py`) validadas por suítes espelhadas próprias (`*_fake_test.py`), permitindo simular respostas válidas, compressões variadas, falhas HTTP, timeouts e cancelamentos sem tráfego real de rede.

#### Scenario: Simulação determinística de falha seguida de failover nos Fakes
- **WHEN** o Fake é configurado para falhar no primeiro espelho com `HTTP 504` e responder com dados sintéticos no segundo espelho
- **THEN** o cliente geoespacial completa a extração usando o segundo espelho em memória sem realizar conexões de socket externas
