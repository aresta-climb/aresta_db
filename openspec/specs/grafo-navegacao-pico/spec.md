# grafo-navegacao-pico Specification

## Purpose

Define o modelo canônico de grafo topológico único de navegação por pico (`Pico.mapa_navegacao`), as regras de deduplicação e fusão de trilhas GPX, a pré-computação altimétrica bidirecional, a validação de conectividade e a compactação binária em `compilado.binarypb`.

## Requirements

### Requirement: Grafo Topológico Centralizado no Pico sem UIDs Internos
O schema `Pico` MUST declarar `mapa_navegacao` (`ONEOF_CONTEUDO` em `mapa_navegacao.yaml` e inline em `compilado.binarypb`) conectando trechos exclusivamente por igualdade exata de coordenadas `E7` nas extremidades e usando apenas `alvo_uid` em destinos, mantendo `reserved` os campos legados de `Setor` e `Grupo`.

#### Scenario: Persistência desacoplada em mapa_navegacao.yaml e expansão no binário
- **WHEN** um pico possui `mapa_navegacao` populado e o croqui é salvo e compilado
- **THEN** `croqui.yaml` armazena apenas a referência `mapa_navegacao: { caminho: mapa_navegacao.yaml }`, os dados curados são gravados em `mapa_navegacao.yaml` com cabeçalho SPDX `ODbL-1.0` e `compilado.binarypb` serializa o conteúdo inline dentro do `Pico`

#### Scenario: Conexão topológica por coordenadas inteiras E7 e vínculo polimórfico por alvo_uid
- **WHEN** dois ou mais `TrechoNavegacao` compartilham o mesmo par inteiro `(latitude_e7, longitude_e7)` em suas extremidades e um `PontoDestinoEscalada` referencia o `uid` de um `Grupo`, `Setor` ou `Escalada`
- **THEN** o grafo reconhece a bifurcação compartilhada sem atribuir NanoIDs próprios aos trechos ou marcos e vincula o destino diretamente à entidade do catálogo via `alvo_uid`

### Requirement: Modalidades Direcionais e Pré-computação Bidirecional de Tobler
Cada `TrechoNavegacao` SHALL suportar modalidades veiculares locais, pedestres e `RAPEL` com sentido `BIDIRECIONAL` ou `APENAS_ORIGEM_DESTINO`. Na compilação, o sistema SHALL re-amostrar as cotas no SRTM `z=14` ignorando `<ele>` do GPX e pré-computar extensão, subida/descida e durações de ida e volta por Tobler.

#### Scenario: Assimetria de tempo entre subida e descida em trecho íngreme
- **WHEN** um trecho bidirecional sobe de `1.100m` para `1.280m` ao longo de `600m`
- **THEN** o compilador registra `subida_ida_metros = 180`, `descida_ida_metros = 0` e calcula `duracao_ida_segundos` substancialmente superior a `duracao_volta_segundos` segundo a inclinação local na função de Tobler

#### Scenario: Restrição unidirecional obrigatória em trecho de rapel
- **WHEN** um trecho é classificado com `modalidade = RAPEL` (ou `sentido = APENAS_ORIGEM_DESTINO`)
- **THEN** o grafo permite travessia apenas de `origem` para `destino` e bloqueia qualquer roteamento de subida no sentido inverso

### Requirement: Deduplicação Bidirecional e Costura Topológica de Arquivos GPX
Na importação de `.gpx`, o motor MUST descartar hashes duplicados, colapsar paradas (`<= 5m`), fundir trechos coincidentes em `0°` ou `180°` (incluindo ida e volta no mesmo GPX) no corredor `<= 10m` / `<= 40°`, fatiar arestas existentes nas bifurcações e conectar pontas (`<= 12m`) preservando circuitos (*loops*) reais.

#### Scenario: Absorção de tronco compartilhado e auto-sobreposição em gravação de exploração
- **WHEN** múltiplos arquivos `.gpx` compartilham a mesma trilha tronco em sentidos iguais ou opostos e um arquivo realiza idas e voltas a ramais laterais
- **THEN** o motor descarta os segmentos redundantes, fatiando o tronco exatamente nos pontos de bifurcação e inserindo no grafo apenas os ramais inéditos conectados por coordenadas `E7` idênticas

#### Scenario: Preservação de circuito fechado entre dois caminhos distintos
- **WHEN** duas trilhas partem do mesmo estacionamento e chegam ao mesmo setor ou cume por encostas fisicamente separadas fora do corredor de `10m`
- **THEN** ambas as rotas são preservadas e conectadas nas duas extremidades formando um ciclo navegável no grafo

### Requirement: Filtragem de Waypoints Desconectados e Marcação de Conflitos
Na importação de `<wpt>`, o sistema MUST medir a distância contra a união da malha existente com todas as trilhas do lote, descartar waypoints a `> 25m` das trilhas, sugerir `alvo_uid` por nome e consolidar pontos a `<= 12m` em um único ponto (fundindo textos iguais ou marcando conflito quando divergentes).

#### Scenario: Waypoint próximo a trilha de outro arquivo do mesmo lote é preservado
- **WHEN** um arquivo `.gpx` contém um waypoint a `350m` de sua própria trilha, mas a `2m` da trilha de outro arquivo `.gpx` do mesmo lote (ou do grafo já existente)
- **THEN** o waypoint é preservado e ancorado por *snap* à trilha correspondente na malha unificada

#### Scenario: Descarte automático de waypoint avulso distante da malha
- **WHEN** um arquivo `.gpx` contém um waypoint localizado a mais de `25m` de todas as trilhas existentes e importadas (ex.: trevo na rodovia a `3 km`)
- **THEN** o waypoint é descartado automaticamente sem remover nenhum segmento de trilha

#### Scenario: Consolidação de múltiplos waypoints divergentes no mesmo local em ponto único com conflito
- **WHEN** dois ou mais waypoints caem num raio `<= 12m` com nomes ou descrições diferentes
- **THEN** o sistema cria apenas um único ponto no grafo contendo as variantes candidatas marcadas como conflito pendente de resolução

### Requirement: Compactação Binária por Deltas E7 e Validação do Dataset de Igarapé
No `compilado.binarypb`, polilinhas da camada base (OSM e isolinhas `10m`/`50m`) SHALL usar sequências `packed repeated sint32` de deltas `E7`, e o validador SHALL exigir caminho desde um `EstacionamentoPico` até cada `PontoDestinoEscalada`, consolidando o dataset real de `br_mg_igarape_pedra_grande` sem conflitos.

#### Scenario: Detecção de setor desconectado de estacionamento pelo validador
- **WHEN** um `PontoDestinoEscalada` está presente no mapa de navegação mas não há sequência conectada de trechos desde nenhum `EstacionamentoPico` até ele
- **THEN** o validador topológico reporta o destino como ilhado/desconectado informando o `alvo_uid` e o nome do setor ou escalada

#### Scenario: Compilação íntegra da prova de conceito de Igarapé
- **WHEN** `br_mg_igarape_pedra_grande` é compilado para `compilado.binarypb`
- **THEN** `Pico.mapa_navegacao.conteudo` contém o grafo deduplicado conectado ao estacionamento, destinos vinculados por `alvo_uid`, curvas de nível `10m`/`50m` e zero conflitos de waypoints em aberto

### Requirement: Preservação Recursiva de Arquivos Aninhados e Fail-Fast na Compilação de Navegação
O pipeline de higienização, salvamento e compilação do banco de dados MUST rastrear recursivamente todos os arquivos `.yaml` e mídias (`caminho_foto`) referenciados dentro de `mapa_navegacao*.yaml` (em memória e em disco) para nunca removê-los como órfãos em salvamentos subsequentes, e MUST falhar explicitamente caso qualquer referência `caminho` de navegação aponte para um arquivo inexistente na compilação.

#### Scenario: Múltiplos salvamentos consecutivos preservam base_navegacao.yaml e fotos de marcos
- **WHEN** um croqui possui `mapa_navegacao.yaml` apontando para `base_vetorial: { caminho: base_navegacao.yaml }` e um `MarcoNavegacao` apontando para `caminho_foto: imagens/marco.webp`, e passa por dois ou mais ciclos consecutivos de salvamento ou limpeza de órfãos
- **THEN** tanto `base_navegacao.yaml` quanto `imagens/marco.webp` permanecem intactos no diretório do croqui e expandidos no artefato compilado

#### Scenario: Falha imediata ao compilar referência YAML de navegação ausente
- **WHEN** `mapa_navegacao` ou `base_vetorial` declara um `caminho` `.yaml` cujo arquivo não existe nem no contexto em memória nem no disco durante a compilação
- **THEN** a compilação interrompe imediatamente lançando erro explícito de arquivo não encontrado em vez de gravar o `caminho` não resolvido dentro do binário compilado
