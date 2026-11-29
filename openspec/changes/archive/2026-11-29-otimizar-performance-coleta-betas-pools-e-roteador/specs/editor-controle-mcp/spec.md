# Spec Delta

## MODIFIED Requirements

### Requirement: Coleta Assíncrona de Betas em Background via MCP com Persistência Incremental por Micro-Lote
O servidor MCP MUST disponibilizar `aresta_coletar_betas` (`"iniciar"`, `"status"`, `"cancelar"`) despachando buscas em pools concorrentes por provedor e roteamento multi-via fora da UI thread, gravando micro-lotes em `betas_nao_scorados` via `CroquiController` sem salvar auto-filtrados em `betas_rejeitados`, pulando com `apenas_sem_coleta=True` apenas vias com betas ou pendentes, ignorando placeholders e reportando falhas em até `aguardar_segundos` (`<= 20.0s`).

#### Scenario: Coleta completa rápida dentro da janela de long-polling
- **WHEN** o cliente MCP chama `aresta_coletar_betas(acao="iniciar", aguardar_segundos=15)` para um conjunto de escaladas cuja busca termina antes do tempo limite de espera
- **THEN** o servidor despacha concorrentemente em pools separados por provedor as queries desacopladas (`<via> <pico>` e `<via> <cidade>`) fora da thread principal do Qt, roteia as URLs válidas contra todas as escaladas não-placeholder do croqui, grava os novos candidatos em `betas_nao_scorados` das escaladas correspondentes via `CroquiController` sem poluir `betas_rejeitados` e retorna imediatamente na mesma chamada `status: "concluido"` com os contadores `total_escaladas`, `escaladas_processadas`, `escaladas_restantes`, `novos_candidatos_adicionados`, `total_escaladas_com_nao_scorados` e `total_candidatos_nao_scorados`

#### Scenario: Coleta de grande porte (1.000+ vias) com retorno parcial e persistência incremental por micro-lote
- **WHEN** o cliente MCP inicia uma coleta para um croqui com centenas ou milhares de escaladas que excede `aguardar_segundos` e depois consulta `aresta_coletar_betas(acao="status")` ou solicita `aresta_coletar_betas(acao="cancelar")`
- **THEN** a chamada retorna `status: "em_andamento"` dentro do limite de `aguardar_segundos` sem bloquear a UI nem estourar o timeout da ponte MCP, cada micro-lote de escaladas cujas queries concluíram nos pools é gravado incrementalmente em `curadoria_betas.conteudo` via `CroquiController`, e caso a coleta seja cancelada, as queries pendentes em todos os pools são canceladas e todo o progresso dos micro-lotes já processados permanece preservado no modelo

#### Scenario: Filtragem automática de escaladas já coletadas com apenas_sem_coleta ativado
- **WHEN** o cliente MCP chama `aresta_coletar_betas(acao="iniciar", apenas_sem_coleta=True)` em um croqui onde parte das escaladas já possui betas publicados em `Escalada.betas` ou candidatos pendentes em `betas_nao_scorados` / `betas_nao_revisados`, enquanto outras escaladas não possuem candidatos (ou possuem apenas rejeições humanas em `betas_rejeitados`)
- **THEN** o sistema executa buscas web exclusivamente para as escaladas que ainda não possuem betas aprovados nem candidatos pendentes (e não têm nome placeholder), preservando `betas_rejeitados` como blocklist contra re-importação de mídias já rejeitadas manualmente
