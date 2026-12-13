# avaliador-betas-subagente Specification

## Purpose
Define a avaliação semântica e pontuação de candidatos a betas (`betas_nao_scorados`) por sub-agentes `AvaliadorBetas` orquestrados via skill e servidor MCP do Editor Aresta.

## Requirements

### Requirement: Avaliação de Betas por Sub-agentes Antigravity
O sistema SHALL delegar a avaliação semântica de `betas_nao_scorados` a sub-agentes `AvaliadorBetas` (ou alternativa equivalente em clientes MCP sem subagentes nativos), calibrando `llm_confidence_score` para as três faixas canônicas (`>= 80` aprovação automática, `30..79` revisão humana, `< 30` rejeição automática), propagando `id_croqui` ao servidor `editor-aresta` e proibindo invocação autônoma de `aresta_remover_betas` durante a avaliação.

#### Scenario: Avaliação de lote de candidatos por sub-agente
- **WHEN** um sub-agente `AvaliadorBetas` é invocado com um lote de escaladas contendo itens em `betas_nao_scorados`
- **THEN** ele MUST analisar os metadados geográficos (nome da via, grau, setor, grupo, croqui, cidade e estado), o título, a URL e os `snippets` coletados de cada candidato.
- **THEN** ele MUST atribuir um score de confiança (`llm_confidence_score` de 0 a 100) e uma justificativa textual (`llm_reasoning`) seguindo rigorosamente os limiares canônicos aplicados por `aresta_pontuar_betas`:
  - **`80 a 100` (Verde — aprovação automática)**: reservado exclusivamente para vídeos, reels, posts ou relatos em primeira mão que inequivocamente mostram ou detalham a escalada daquela via específica naquele pico, sendo promovidos diretamente para `Escalada.betas`.
  - **`30 a 79` (Amarelo — revisão humana)**: menções parciais, fotos ambíguas ou qualquer candidato que o avaliador queira submeter à verificação manual humana em `betas_nao_revisados`.
  - **`0 a 29` (Vermelho — rejeição automática)**: ruído, vias homônimas em outros locais ou páginas que apenas referenciam PDFs ou guias antigos (como Scribd e agregadores), sendo descartados diretamente para `betas_rejeitados`.
- **THEN** os candidatos avaliados MUST ser submetidos via MCP (`aresta_pontuar_betas`), sem invocar `aresta_remover_betas` de forma autônoma.

### Requirement: Orquestração no Workflow Antigravity
O sistema SHALL disponibilizar as skills `coletar_betas_croqui`, `avaliar_betas_croqui` e `resolver_feedback_croqui` operando com o servidor MCP `editor-aresta` e propagando `id_croqui` em múltiplas janelas, cobrindo coleta, listagem paginada, pontuação com triagem automática (`>= 80` / `30..79` / `< 30`), enfileiramento manual para revisão e remoção explícita.

#### Scenario: Coleta autônoma de betas via MCP em croqui de qualquer porte
- **WHEN** o usuário solicita ao agente conectado via MCP a coleta de betas do croqui (ou de um setor específico) usando a skill `coletar_betas_croqui`
- **THEN** o agente MUST identificar e propagar `id_croqui` quando houver múltiplos croquis abertos, invocar `aresta_coletar_betas(acao="iniciar")` e acompanhar o progresso via `aresta_coletar_betas(acao="status")` (ou agendamento de timer) até que `status` seja `"concluido"`, sem bloquear a UI do Editor Aresta e preservando o progresso incremental em micro-lotes

#### Scenario: Execução orquestrada da avaliação paginada de betas não scorados
- **WHEN** o usuário solicita ao agente conectado via MCP a avaliação dos betas não scorados usando a skill `avaliar_betas_croqui`
- **THEN** o agente MUST propagar `id_croqui` em todas as chamadas ao servidor `editor-aresta`, consultar as escaladas pendentes de forma paginada com `aresta_listar_betas_nao_scorados`, avaliar em lotes paralelos (via `AvaliadorBetas` no Antigravity ou alternativa equivalente no cliente MCP ativo) e persistir as avaliações via `aresta_pontuar_betas` (que aplica aprovação automática `>= 80`, revisão humana `30..79` e rejeição automática `< 30`)

#### Scenario: Adição e remoção explícita de betas na curadoria via skills MCP
- **WHEN** o usuário ou mantenedor solicita explicitamente adicionar um link de beta para revisão ou remover um beta específico de uma escalada
- **THEN** o agente MUST utilizar `aresta_adicionar_betas_revisao` para enfileirar o link para revisão humana ou `aresta_remover_betas` para removê-lo da escalada/fila (registrando em `betas_rejeitados` por padrão contra re-scraping)
