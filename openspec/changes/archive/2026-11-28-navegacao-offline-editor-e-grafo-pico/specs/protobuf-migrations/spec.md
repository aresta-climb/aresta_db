# Spec Delta

## ADDED Requirements

### Requirement: Migração de Coordenadas e Trilhas para Mapa de Navegação do Pico
O sistema SHALL fornecer `0006_migrar_navegacao_pico.py` (e `0006_migrar_navegacao_pico_test.py`) para migrar `localizacao_estacionamento`, `localizacao_escalada` e `trilhas` de `Setor` e `Grupo` para `Pico.mapa_navegacao` (`mapa_navegacao.yaml`), deduplicando estacionamentos, vinculando `alvo_uid` e removendo as chaves legadas.

#### Scenario: Conversão de setores com estacionamento compartilhado e trilhas legadas
- **WHEN** a migração `0006` processa um croqui cujos setores possuem `localizacao_estacionamento` idênticas, `localizacao_escalada` distintas e entradas em `trilhas`
- **THEN** o script gera `mapa_navegacao.yaml` referenciado no `Pico` contendo um único `EstacionamentoPico` deduplicado, `PontoDestinoEscalada` apontando para o `uid` de cada setor, os trechos convertidos e remove `localizacao_estacionamento`, `localizacao_escalada` e `trilhas` dos arquivos dos setores atualizando `ultima_migracao` para `6`

#### Scenario: Idempotência em croqui sem dados legados de trilha ou coordenadas de setor
- **WHEN** a migração `0006` processa um croqui onde nenhum setor ou grupo possui coordenadas legadas ou `trilhas`
- **THEN** o script preserva os setores intactos sem criar `mapa_navegacao.yaml` vazio desnecessário e atualiza `ultima_migracao` para `6`
