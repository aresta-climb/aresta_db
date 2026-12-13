# Spec Delta

## ADDED Requirements

### Requirement: Criação e Atualização de Pull Request via MCP Acoplada à Interface Gráfica
O servidor MCP MUST expor `aresta_criar_pull_request` (`requer_croqui=True`, `executar_na_thread_qt=False`) operando apenas em `ExperimentalWorkspace`, com progresso visível na GUI, diálogo de sucesso não-modal e timeout estendido no proxy multi-janela.

#### Scenario: Criação de nova Pull Request via MCP com feedback visual não-modal na GUI
- **WHEN** o cliente MCP chama `aresta_criar_pull_request` em um croqui aberto em `ExperimentalWorkspace` com sessão autenticada válida, `titulo` e `descricao`
- **THEN** o sistema salva alterações pendentes (quando `salvar_antes=True`), valida compilação limpa, executa `TarefaPublicacao` exibindo o progresso na janela do Editor sem congelar a UI, atualiza `croqui_experimental.yaml`, exibe `DialogoSucessoPR` em modo não-modal (`show()`) e retorna imediatamente `{status, modo, pr_number, pr_url, nome_branch, arquivos_modificados}`

#### Scenario: Escape gate para erros de compilação em aresta_criar_pull_request
- **WHEN** o croqui possui erros de compilação e o cliente MCP chama `aresta_criar_pull_request` com `permitir_com_erros_compilacao=False` (padrão)
- **THEN** o servidor MCP recusa o envio retornando `isError: True` com a lista de erros de compilação e orientação para confirmar explicitamente com `permitir_com_erros_compilacao=True` caso deseje enviar para revisão remota
- **AND** quando chamado novamente com `permitir_com_erros_compilacao=True`, a publicação prossegue normalmente

#### Scenario: Pré-visualização segura com dry_run ativado
- **WHEN** o cliente MCP chama `aresta_criar_pull_request(dry_run=True)`
- **THEN** o sistema executa as validações de workspace, loja, sessão, compilação e diff de arquivos, retornando `{status: "previa", modo_previsto, arquivos_modificados, pr_existente_url}` sem executar commit, push ou criação de PR

#### Scenario: Rejeição fail-fast em modos sem suporte ou sem sessão autenticada
- **WHEN** `aresta_criar_pull_request` é invocada em `LocalRepoWorkspace`, `HeadlessWorkspace`, sem sessão autenticada válida ou com atualização pendente na loja
- **THEN** o servidor MCP retorna `isError: True` com mensagem descritiva antes de iniciar qualquer operação Git ou HTTP

#### Scenario: Retorno estruturado em caso de conflito remoto na branch da PR existente
- **WHEN** o croqui possui uma PR aberta cuja branch remota diverge com conflito de merge das alterações locais durante `aresta_criar_pull_request`
- **THEN** o sistema interrompe o push sem abrir diálogo modal bloqueante e retorna `{status: "conflito", nome_branch, arquivos_conflito, mensagem}`

### Requirement: Diagnóstico Enriquecido de Qualidade para Hillclimb e Roteamento Multi-Janela
A ferramenta `aresta_avaliar_qualidade` MUST operar com `requer_croqui=True` (com roteamento proxy multi-janela) e retornar regras, metas, autonomia de IA, lista completa de ferramentas MCP e skills, `detalhes` por sub-critério e `pendencias` paginadas por `UID`.

#### Scenario: Roteamento multi-janela e avaliação do croqui em memória por aresta_avaliar_qualidade
- **WHEN** dois croquis distintos estão abertos em janelas separadas e o cliente MCP chama `aresta_avaliar_qualidade(id_croqui="<croqui_secundario>")` na porta primária
- **THEN** o servidor encaminha a chamada via proxy para a janela dona de `<croqui_secundario>` e avalia o estado atual em memória daquele croqui (e quando chamado sem croqui aberto, retorna erro da guarda defensiva)

#### Scenario: Diagnóstico completo por UID, regras, ferramentas MCP e autonomia para hillclimb
- **WHEN** o cliente MCP chama `aresta_avaliar_qualidade` (com ou sem `id_tarefa`, `offset_pendencias` e `limite_pendencias`)
- **THEN** cada tarefa retornada inclui `tipo_pontuacao`, `meta_proporcao`, `minimo_para_concluir`, `faltam_para_concluir`, `ganho_por_item_aprox`, `regra_pontuacao`, `autonomia_ia`, `ferramentas_mcp`, `skills_recomendadas`, `orientacao_handoff_humano`, `detalhes` específicos dos sub-critérios e a fatia paginada de `pendencias` com `uid`, `nome`, `campos_faltantes`, `alvo_mcp`, `total_pendencias` e `tem_mais_pendencias`

## MODIFIED Requirements

### Requirement: Pontuação Atômica e Enxuta de Betas via MCP (aresta_pontuar_betas)
O servidor MCP MUST disponibilizar `aresta_pontuar_betas`, delegando a `CroquiController.pontuar_betas_em_lote` para pontuar `betas_nao_scorados` em um `CmdMacro` aplicando triagem automática nos limiares canônicos (`>= 80` aprova, `30..79` revisão humana, `< 30` rejeita) e explicitando as três faixas na descrição da ferramenta.

#### Scenario: Pontuação em lote de múltiplas escaladas preservando snippets e ordenação decrescente
- **WHEN** o cliente MCP chama `aresta_pontuar_betas` informando candidatos com scores `>= 80`, entre `30` e `79`, e `< 30` junto com `llm_reasoning`
- **THEN** o servidor valida todos os UIDs, URLs e scores antecipadamente, promove candidatos `>= 80` diretamente para `Escalada.betas` (deduplicando por URL normalizada), move candidatos `30..79` para `betas_nao_revisados` em ordem decrescente de score preservando `midia`, `snippets`, `match_multiplas_fontes` e `match_nome_no_snippet` da RAM, move candidatos `< 30` para `betas_rejeitados`, remove os itens avaliados de `betas_nao_scorados` em um único `CmdMacro` reversível por `undo()` e retorna os contadores atualizados incluindo `aprovados_automaticamente`, `enviados_revisao_humana` e `rejeitados_automaticamente`

#### Scenario: Rejeição fail-fast ao receber UID, URL, score ou justificativa inválidos
- **WHEN** `aresta_pontuar_betas` recebe `escalada_uid` inexistente, `url` ausente de `betas_nao_scorados`, `llm_confidence_score` fora de `0..100` (ou booleano) ou `llm_reasoning` vazio em qualquer item
- **THEN** a chamada lança erro antes de empilhar qualquer comando no histórico e o `CroquiModel` permanece inalterado
