# Spec Delta

## MODIFIED Requirements

### Requirement: Coleta Assíncrona de Betas em Background via MCP com Persistência Incremental por Micro-Lote
O servidor MCP MUST disponibilizar `aresta_coletar_betas` (`"iniciar"`, `"status"`, `"cancelar"`) executando buscas desacopladas e roteamento multi-via fora da UI thread, gravando micro-lotes em `betas_nao_scorados` via `CroquiController` sem salvar auto-filtrados em `betas_rejeitados`, pulando com `apenas_sem_coleta=True` apenas vias com betas aprovados ou pendentes, ignorando placeholders e reportando falhas explicitamente dentro de `aguardar_segundos` (`<= 20.0s`).

#### Scenario: Coleta completa rápida dentro da janela de long-polling
- **WHEN** o cliente MCP chama `aresta_coletar_betas(acao="iniciar", aguardar_segundos=15)` para um conjunto de escaladas cuja busca termina antes do tempo limite de espera
- **THEN** o servidor executa a busca multi-fonte com queries desacopladas (`<via> <pico>` e `<via> <cidade>`) fora da thread principal do Qt, roteia as URLs válidas contra todas as escaladas não-placeholder do croqui, grava os novos candidatos em `betas_nao_scorados` das escaladas correspondentes via `CroquiController` sem poluir `betas_rejeitados` e retorna imediatamente na mesma chamada `status: "concluido"` com os contadores `total_escaladas`, `escaladas_processadas`, `escaladas_restantes`, `novos_candidatos_adicionados`, `total_escaladas_com_nao_scorados` e `total_candidatos_nao_scorados`

#### Scenario: Coleta de grande porte (1.000+ vias) com retorno parcial e persistência incremental por micro-lote
- **WHEN** o cliente MCP inicia uma coleta para um croqui com centenas ou milhares de escaladas que excede `aguardar_segundos` e depois consulta `aresta_coletar_betas(acao="status")` ou solicita `aresta_coletar_betas(acao="cancelar")`
- **THEN** a chamada retorna `status: "em_andamento"` dentro do limite de `aguardar_segundos` sem bloquear a UI nem estourar o timeout da ponte MCP, cada micro-lote concluído em segundo plano é gravado incrementalmente em `curadoria_betas.conteudo` via `CroquiController`, e caso a coleta seja cancelada, todo o progresso dos micro-lotes já processados permanece preservado no modelo

#### Scenario: Filtragem automática de escaladas já coletadas com apenas_sem_coleta ativado
- **WHEN** o cliente MCP chama `aresta_coletar_betas(acao="iniciar", apenas_sem_coleta=True)` em um croqui onde parte das escaladas já possui betas publicados em `Escalada.betas` ou candidatos pendentes em `betas_nao_scorados` / `betas_nao_revisados`, enquanto outras escaladas não possuem candidatos (ou possuem apenas rejeições humanas em `betas_rejeitados`)
- **THEN** o sistema executa buscas web exclusivamente para as escaladas que ainda não possuem betas aprovados nem candidatos pendentes (e não têm nome placeholder), preservando `betas_rejeitados` como blocklist contra re-importação de mídias já rejeitadas manualmente

### Requirement: Adição e Remoção de Betas por URL na Curadoria via MCP
O servidor MCP MUST disponibilizar `aresta_adicionar_betas_revisao` e `aresta_remover_betas`, operando por `(escalada_uid, url)` com normalização/identidade canônica de URL e reversibilidade atômica via `QUndoStack`.

#### Scenario: Adição de beta para revisão sem nota e com nota (incluindo resgate de rejeitados)
- **WHEN** o cliente MCP chama `aresta_adicionar_betas_revisao` com itens contendo `escalada_uid`, `url` e opcionalmente `titulo`, `fonte`, `snippets`, `llm_confidence_score` e `llm_reasoning`
- **THEN** o sistema valida todos os itens previamente (*fail-fast*), normaliza a URL, infere `FonteMidia` quando omitida, resgata o item caso esteja em `betas_rejeitados`, mantém intacto se já aprovado em `Escalada.betas`, e insere/atualiza o item em `betas_nao_revisados` (ordenado por score decrescente quando informado score + justificativa) ou em `betas_nao_scorados` (quando sem nota) em um único `CmdMacro`

#### Scenario: Rejeição fail-fast ao informar parâmetros inválidos em aresta_adicionar_betas_revisao
- **WHEN** um item em `aresta_adicionar_betas_revisao` informa `escalada_uid` inexistente, URL inválida/não classificável, `fonte` inválida, apenas um entre `llm_confidence_score` e `llm_reasoning`, ou score fora de `0..100`
- **THEN** a chamada falha antes de empilhar qualquer comando no histórico e o `CroquiModel` permanece inalterado

#### Scenario: Remoção de beta por URL com bloqueio contra re-scraping ou exclusão definitiva
- **WHEN** o cliente MCP chama `aresta_remover_betas` informando `escalada_uid` e `url` (com `bloquear_futura_coleta=True` padrão ou `False`)
- **THEN** o sistema remove a mídia correspondente de `Escalada.betas`, `betas_nao_revisados` ou `betas_nao_scorados`, movendo-a para `betas_rejeitados` quando `bloquear_futura_coleta=True` ou excluindo-a também de `betas_rejeitados` quando `bloquear_futura_coleta=False`, em um único `CmdMacro` reversível por `undo()`/`redo()`

#### Scenario: Rejeição fail-fast ao tentar remover URL ausente em aresta_remover_betas
- **WHEN** `aresta_remover_betas` recebe `escalada_uid` inexistente ou `url` não encontrada nas listas aplicáveis da escalada
- **THEN** a chamada falha antes de alterar qualquer estado no `CroquiModel` e retorna `isError: True`
