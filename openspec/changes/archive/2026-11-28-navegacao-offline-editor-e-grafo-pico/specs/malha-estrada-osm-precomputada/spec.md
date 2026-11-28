# Spec Delta

## ADDED Requirements

### Requirement: Reutilização do Cliente Overpass e Transporte Streaming Compartilhados
O gerador de malha rodoviária regional (`gerar_malha_estrada_lib.py`) SHALL delegar toda execução HTTP em blocos, descompressão (`zstd`, `br`, `gzip`, `deflate`), failover entre espelhos Overpass, notificação de progresso e cancelamento cooperativo com `/api/kill_my_queries` ao módulo centralizado `clientes-geoespaciais-compartilhados`, eliminando duplicação de código de transporte e preservando integralmente os resultados de anéis e portais.

#### Scenario: Paridade comportamental na geração da malha viária usando o cliente compartilhado
- **WHEN** `gerar_malha_estrada` executa sobre um pico utilizando o `ClienteOverpass` e o transporte streaming compartilhados
- **THEN** os nós amostrados nos 3 anéis concêntricos, durações, distâncias e portais de borda permanecem idênticos ao contrato vigente, respeitando failover e cancelamento cooperativo
