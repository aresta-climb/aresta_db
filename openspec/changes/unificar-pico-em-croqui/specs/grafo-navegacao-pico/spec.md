# Spec Delta

## MODIFIED Requirements

### Requirement: Grafo Topológico Centralizado no Pico sem UIDs Internos
O schema `Croqui` MUST declarar `mapa_navegacao` (`ONEOF_CONTEUDO` apontando para `MapaNavegacao` em `mapa_navegacao.yaml` e inline em `compilado.binarypb`) conectando trechos exclusivamente por igualdade exata de coordenadas `E7` nas extremidades e usando apenas `alvo_uid` em destinos, mantendo `reserved` os campos legados de `Setor` e `Grupo`.

#### Scenario: Persistência desacoplada em mapa_navegacao.yaml e expansão no binário
- **WHEN** um croqui possui `mapa_navegacao` populado e o croqui é salvo e compilado
- **THEN** `croqui.yaml` armazena apenas a referência `mapa_navegacao: { caminho: mapa_navegacao.yaml }` na raiz, os dados curados são gravados em `mapa_navegacao.yaml` com cabeçalho SPDX `ODbL-1.0` e `compilado.binarypb` serializa o conteúdo inline em `Croqui.mapa_navegacao` (espelhado em `picos[0].mapa_navegacao` durante a convivência `v4`)

#### Scenario: Conexão topológica por coordenadas inteiras E7 e vínculo polimórfico por alvo_uid
- **WHEN** dois ou mais `TrechoNavegacao` compartilham o mesmo par inteiro `(latitude_e7, longitude_e7)` em suas extremidades e um `PontoDestinoEscalada` referencia o `uid` de um `Grupo`, `Setor` ou `Escalada`
- **THEN** o grafo reconhece a bifurcação compartilhada sem atribuir NanoIDs próprios aos trechos ou marcos e vincula o destino diretamente à entidade do catálogo via `alvo_uid`

### Requirement: Compactação Binária por Deltas E7 e Validação do Dataset de Igarapé
No `compilado.binarypb`, polilinhas da camada base (OSM e isolinhas `10m`/`50m`) SHALL usar sequências `packed repeated sint32` de deltas `E7`, e o validador SHALL exigir caminho desde um `Estacionamento` até cada `PontoDestinoEscalada`, consolidando o dataset real de `br_mg_igarape_pedra_grande` sem conflitos.

#### Scenario: Detecção de setor desconectado de estacionamento pelo validador
- **WHEN** um `PontoDestinoEscalada` está presente no mapa de navegação mas não há sequência conectada de trechos desde nenhum `Estacionamento` até ele
- **THEN** o validador topológico reporta o destino como ilhado/desconectado informando o `alvo_uid` e o nome do setor ou escalada

#### Scenario: Compilação íntegra da prova de conceito de Igarapé
- **WHEN** `br_mg_igarape_pedra_grande` é compilado para `compilado.binarypb`
- **THEN** `Croqui.mapa_navegacao.conteudo` contém o grafo deduplicado conectado ao estacionamento, destinos vinculados por `alvo_uid`, curvas de nível `10m`/`50m` e zero conflitos de waypoints em aberto
