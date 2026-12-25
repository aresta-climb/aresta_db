# agente-ia-resolucao-feedbacks-croqui Specification

## Purpose
Define o comportamento de resolução automatizada e sob demanda (`/ai-fix`) de feedbacks de croqui em Issues e Pull Requests usando visão multimodal com régua cartesiana, localização em cascata de arquivos, validação local com autoretry e isolamento estrito de escopo em `database/<croqui_id>/`.

## Requirements

### Requirement: Disparo Automático em Issues de Feedback de Croqui
O sistema MUST substituir o workflow do GitHub Actions (`ai-feedback-solver.yml`) por uma Scheduled Automation remota no Google Antigravity (`triagem-de-feedbacks`, Gemini 4 Hydrogen, 4x/dia às 01h/07h/13h/19h BRT e disparo sob demanda via `Run Now` ou `/triagem-de-feedbacks`), utilizando token downscoped do `Aresta Climb Triagem`.

#### Scenario: Issue aberta com feedback acionável sobre croqui
- **WHEN** a Automation remota (ou disparo manual `/triagem-de-feedbacks`) seleciona na fila uma Issue aberta com `feedback:croqui` sem label `ia:*` contendo `croqui_id` e solicitação acionável dentro do limite seguro de impacto
- **THEN** o agente aplica e compila a alteração via Editor Headless em `database/<croqui_id>/`, executa `validar-e-publicar` criando a branch `ai-fix/issue-<numero>`, realiza commit assinado (`Signed-off-by`) contendo `Fixes #<numero>`, abre Pull Request para `main`, comenta o link da PR e aplica a label `ia:pr-aberta`

#### Scenario: Issue aberta com feedback não acionável ou ambíguo
- **WHEN** uma Issue com `feedback:croqui` solicitar edição geométrica complexa de traçados vetoriais do zero, referir-se a falha do aplicativo móvel ou não contiver informações suficientes para edição segura
- **THEN** o agente executa `marcar-aguardando-humano`, o sistema restaura `database/<croqui_id>/`, abstém-se de criar Pull Request, publica comentário explicativo orientando resposta com `/ai-fix <instruções>` e aplica a label `ia:aguardando-humano`

### Requirement: Disparo Sob Demanda via Comando /ai-fix em Issues e Pull Requests
O sistema MUST processar comandos `/ai-fix` publicados em comentários de Issues ou Pull Requests exclusivamente quando o autor possuir associação `OWNER`, `MEMBER` ou `COLLABORATOR` e o comentário for posterior à última resposta de `aresta-climb-triagem[bot]`, priorizando o item na fila e liberando Mudanças Maiores.

#### Scenario: Mantenedor comenta /ai-fix em uma Issue sem Pull Request aberta
- **WHEN** um mantenedor autorizado comenta `/ai-fix <instruções>` em uma Issue de feedback que ainda não possui Pull Request ativa na branch `ai-fix/issue-<numero>`
- **THEN** o sistema MUST priorizar a Issue no topo da fila, dispensar a trava de Mudança Maior, aplicar e compilar as alterações via Editor Headless em `database/<croqui_id>/`, abrir a Pull Request correspondente, comentar o link na Issue e aplicar `ia:pr-aberta`

#### Scenario: Mantenedor comenta /ai-fix em Issue que já possui Pull Request aberta ou diretamente na Pull Request
- **WHEN** um mantenedor autorizado comenta `/ai-fix <instruções>` em uma Issue cuja branch `ai-fix/issue-<numero>` já possui Pull Request aberta, ou comenta diretamente em uma Pull Request existente que modifica `database/<croqui_id>/`
- **THEN** o sistema MUST aplicar as novas alterações sobre a branch da Pull Request existente via Editor Headless, validar Hard Jail e compilação, realizar novo commit assinado (`Signed-off-by`) com push para a mesma branch e publicar um comentário confirmando a atualização da Pull Request

#### Scenario: Usuário não autorizado comenta /ai-fix
- **WHEN** um usuário sem associação `OWNER`, `MEMBER` ou `COLLABORATOR` publica um comentário contendo `/ai-fix`
- **THEN** `listar-pendentes` MUST ignorar o comentário sem reenfileirar a Issue nem autorizar Mudanças Maiores

### Requirement: Autenticação Downscoped do Aresta Climb Triagem e Controle de Fila Anti-Reprocessamento
O sistema MUST autenticar operações no GitHub exclusivamente como `aresta-climb-triagem[bot]` via *Installation Token* efêmero com *downscoping* estrito para o repositório alvo (`contents`, `pull_requests` e `issues`), e controlar o estado de cada Issue com labels `ia:*` para impedir reprocessamento entre rodadas.

#### Scenario: Emissão de Installation Token restrito ao repositório alvo
- **WHEN** a CLI solicita autenticação usando `ARESTA_CLIMB_BOT_GITHUB_APP_CLIENT_ID`, `ARESTA_CLIMB_BOT_GITHUB_APP_PRIVATE_KEY` e `ARESTA_CLIMB_BOT_GITHUB_APP_INSTALLATION_ID` para um repositório da organização
- **THEN** o autenticador assina um JWT RS256 curto, solicita um *Installation Token* restrito apenas ao repositório alvo e às permissões `contents`, `pull_requests` e `issues`
- **AND** configura a identidade Git local para `aresta-climb-triagem[bot]` garantindo assinatura DCO (`Signed-off-by`)

#### Scenario: Issue já processada não volta para a fila sem novo comando /ai-fix
- **WHEN** uma Issue aberta possui uma das labels `ia:pr-aberta`, `ia:aguardando-humano` ou `ia:investigado` e não possui comentário mais recente de mantenedor autorizado contendo `/ai-fix`
- **THEN** `listar-pendentes` MUST omitir essa Issue da fila da rodada

#### Scenario: Encerramento econômico com fila vazia e respeito ao teto por rodada
- **WHEN** `listar-pendentes` é executado com `limite=5`
- **THEN** se não houver pendências, retorna lista vazia em JSON permitindo encerramento imediato da rodada
- **AND** se houver mais de 5 pendências, retorna no máximo 5 priorizando comentários `/ai-fix` de mantenedores primeiro e, depois, Issues `feedback:croqui` em ordem FIFO

### Requirement: Preparação Determinística de Contexto Warm-Start e Publicação via CLI sem LLM
O sistema MUST fornecer uma CLI determinística (`listar-pendentes`, `preparar-contexto`, `validar-e-publicar` e `marcar-aguardando-humano`) livre de clientes HTTP do Google AI Studio, entregando ao agente Antigravity o pacote *Warm-Start*, o screenshot local e as validações transacionais de Hard Jail, SPDX `ODbL-1.0`, compilação Protobuf e Guarda de Mudança Maior.

#### Scenario: Preparação do contexto Warm-Start e captura de tela local
- **WHEN** o agente executa `preparar-contexto --numero <N>` para uma Issue de `feedback:croqui` com screenshot anexado
- **THEN** a CLI MUST identificar o `croqui_id`, montar o índice completo de `UID`s e a subárvore em foco, salvar a captura de tela localmente e retornar o JSON estruturado do contexto

#### Scenario: Identificação de croqui a partir dos arquivos de uma Pull Request
- **WHEN** `preparar-contexto --numero <N>` é executado sobre uma Pull Request que recebeu `/ai-fix`
- **THEN** a CLI MUST derivar o `croqui_id` dos caminhos `database/<croqui_id>/...` modificados na Pull Request e informar a branch `head` correspondente

#### Scenario: Validação de Hard Jail, SPDX, compilação e Mudança Maior antes do commit
- **WHEN** o agente aciona `validar-e-publicar` após editar `database/<croqui_id>/` via Editor Headless
- **THEN** a CLI MUST validar extensões permitidas, cabeçalhos SPDX `ODbL-1.0` / `Copyright (C)`, compilação em diretório temporário via `deploy_generated` e o diff semântico da Guarda de Mudança Maior antes de efetuar commit `-s` e abrir ou atualizar a Pull Request

#### Scenario: Desistência ou bloqueio com restauração segura via marcar-aguardando-humano
- **WHEN** o relato for ambíguo, fora de escopo ou bloqueado pela Guarda de Mudança Maior sem `/ai-fix`
- **THEN** a CLI MUST restaurar `database/<croqui_id>/`, abster-se de criar Pull Request, publicar comentário explicativo orientando `/ai-fix <instruções>` e aplicar a label `ia:aguardando-humano`

### Requirement: Reconciliação Automática de Pull Requests com Conflito ou Migração Defasada
O fluxo `triagem-de-feedbacks` SHALL detectar Pull Requests abertas internas ao repositório (`edicao-*`, `sugestao-*`, `proposta-*`, excluindo forks) com conflito contra a `main` ou `ultima_migracao` defasada, reconciliando-as por um único commit de merge *fast-forward* sem commits intermediários nem reescrita de histórico.

#### Scenario: Inclusão de PRs conflitantes ou com migração defasada em `listar-pendentes`
- **WHEN** `listar-pendentes --limite 5` for executado e houver vagas após priorizar comandos `/ai-fix` e Issues `feedback:croqui`
- **THEN** o orquestrador SHALL incluir PRs abertas do próprio repositório com branch `edicao-*`, `sugestao-*` ou `proposta-*` (excluindo forks e PRs com label `ia:aguardando-humano`) que estejam em conflito confirmado na API REST (`mergeable is False` ou `mergeable_state == "dirty"`, ignorando `mergeable is None` ainda em cálculo) ou com `ultima_migracao != esperada`, atribuindo `motivo_entrada="reconciliacao_pr"` e `prioridade_ordenacao=2` em ordem FIFO

#### Scenario: Publicação de reconciliação com Hard Jail sobre união, invariantes de merge e push fast-forward
- **WHEN** `validar-e-publicar --reconciliacao-pr` for executado após `git merge --no-ff --no-commit origin/main`, eventual `aplicar_migracoes()` e resolução via `SessaoEditorHeadless` dentro do mesmo merge pendente (`MERGE_HEAD` ativo)
- **THEN** a CLI SHALL validar Hard Jail comparando contra a união dos arquivos da PR e de `origin/main` (permitindo subpastas legítimas da `main` como `i18n/`), cabeçalhos SPDX `ODbL-1.0`, `ultima_migracao == esperada` e compilação limpa via `deploy_generated` (dispensando a Guarda de Mudança Maior)
- **AND** SHALL exigir `MERGE_HEAD` presente, criar o único commit de merge assinado com DCO (`-s`), verificar antes do push que `HEAD^1 == origin/<branch>`, `HEAD^2 == origin/main` e `git diff --name-only origin/main HEAD` está restrito a `database/<croqui_id>/`, realizar `git push origin HEAD:refs/heads/<branch>` estritamente sem `--force` nem `--force-with-lease`, comentar o resumo e aplicar a label de rastreio `ia:pr-reconciliada`

#### Scenario: Escalonamento seguro e limpeza de `MERGE_HEAD` em conflito ambíguo ou falha persistente
- **WHEN** a reconciliação encontrar edições contraditórias no mesmo campo ou entidade, ou falha persistente de validação/sem alterações
- **THEN** o agente/CLI SHALL garantir que nenhum `MERGE_HEAD` residual permaneça pendente entre itens da fila e acionar `marcar-aguardando-humano`, comentando o diagnóstico na PR e aplicando `ia:aguardando-humano` para evitar reprocessamento a cada 6 horas
