# Design

## Context

Veja `proposal.md` para a motivação e a dispensa explícita de PEA.

No estado atual:
- `aresta_db` roda `.github/workflows/ai-feedback-solver.yml` disparado por `issues: labeled` e `issue_comment`, chamando `serving/resolver_feedback_ia.py` $\rightarrow$ `orquestrador_resolucao_feedback.py` $\rightarrow$ `cliente_gemini_feedback.py` contra o Google AI Studio (`GEMINI_API_KEY`).
- Os 5 repositórios do ecossistema (`aresta_app`, `aresta_db`, `fixalog`, `aresta_backend`, `arestaclimb.com`) já importam automaticamente skills compartilhadas de `aresta_api/skills` via `.agents/skills.json`.
- O `aresta-alertas-worker` (`aresta_backend`) já rotula todas as Issues de Sentry nos 5 repositórios com `origem:producao`, `origem:teste` ou `origem:dev`, e o `app-feedback` rotula relatos reais com `feedback:croqui`, `feedback:app`, `feedback:aplicativo`, `feedback:protocolo` e `feedback:sugestao`.

## Goals / Non-Goals

**Goals:**
- Substituir integralmente o workflow de GitHub Actions + AI Studio no `aresta_db` por uma Scheduled Automation remota no Antigravity (`triagem-de-feedbacks`, Gemini 4 Hydrogen, 4x/dia às 01h/07h/13h/19h BRT, teto de 5 issues/rodada, com disparo manual via `Run Now` ou `/triagem-de-feedbacks`).
- Fornecer a infraestrutura compartilhada em `aresta_api` (`src/triagem_github_bot.py` + `skills/investigacao-bugs-producao/SKILL.md`) e `.agents/environment.json` nos 5 repositórios para a segunda Scheduled Automation remota (`investigacao-bugs-producao`, Gemini 4 Neon, 2x/dia às 06h/18h BRT, teto de 2 issues/rodada).
- Garantir autenticação exclusiva via `Aresta Climb Bot` (`aresta-climb-bot[bot]`) com *downscoping* estrito por repositório e assinatura DCO (`Signed-off-by`), permitindo aprovação nativa de PRs pelo mantenedor humano.
- Preservar integralmente as guardas determinísticas do `aresta_db` (Hard Jail em `database/<croqui_id>/`, SPDX `ODbL-1.0`, compilação Protobuf e Guarda de Mudança Maior) e manter `.github/workflows/pr-integrator.yml` intocado.

**Non-Goals:**
- Não alterar nenhum contrato canônico (`.proto`, `openapi/` ou `sql/`) nem regras de produto do aplicativo móvel.
- Não usar a cota do Antigravity para workloads contínuos de produção voltados a usuários finais (como o pipeline de câmeras da PEA-0005).
- Não processar erros de `origem:dev` ou `origem:teste`, salvo *override* explícito via comentário `/ai-fix` de mantenedor autorizado.

## Decisions

### 1. Biblioteca compartilhada `aresta_api/src/triagem_github_bot.py`
- **Escolha**: Centralizar em `aresta_api` (já presente como submódulo Python 3.13 + `uv` em todos os 5 repositórios) a emissão de *Installation Token* downscoped do `Aresta Climb Bot` (JWT RS256 via `pyjwt` + `cryptography`), a máquina de estados de labels (`ia:pr-aberta`, `ia:investigado`, `ia:aguardando-humano`), a detecção universal de comandos `/ai-fix` posteriores à última mensagem do bot e os filtros de elegibilidade (`modo="croqui"` e `modo="producao"`).
- **Alternativas descartadas**: Duplicar o gerador JWT em cada repositório ou acoplá-lo apenas em `aresta_db`/`aresta_backend`. Como os 5 repos já referenciam `aresta_api` via submódulo e `.agents/skills.json`, centralizar ali elimina duplicação e permite CLI direta (`python -m src.triagem_github_bot ...`).

### 2. Separação em 2 Skills e 2 Cloud Automations independentes
- **Escolha**:
  - `aresta_db/.agents/skills/triagem-de-feedbacks/SKILL.md`: exclusiva do `aresta_db`, executada no modelo **Gemini 4 Hydrogen** (`Flash`) 4x/dia (`CRON_TZ=America/Sao_Paulo 0 1,7,13,19 * * *`), limite 5 issues/rodada.
  - `aresta_api/skills/investigacao-bugs-producao/SKILL.md`: importada automaticamente nos 5 repos via `.agents/skills.json`, executada no modelo **Gemini 4 Neon** (`Pro`) 2x/dia (`CRON_TZ=America/Sao_Paulo 0 6,18 * * *`), limite 2 issues/rodada.
- **Racional**: Isola o container leve do `aresta_db` (Python + Qt Headless) do ambiente multi-stack dos 5 repos, protege a cota `Pro` de rodadas triviais de croquis e evita competições de horário na janela móvel de 5h.

### 3. CLI determinística sem LLM no `aresta_db` (`serving/resolver_feedback_ia.py`)
- **Escolha**: Remover `cliente_gemini_feedback*.py` e o loop multi-turno de LLM do `orquestrador_resolucao_feedback.py`, expondo 4 subcomandos determinísticos e testados em 100% de cobertura para o agente Antigravity orquestrar:
  1. `listar-pendentes --limite 5`: retorna JSON com fila priorizada (`/ai-fix` $\rightarrow$ `feedback:croqui` FIFO) via `triagem_github_bot`.
  2. `preparar-contexto --numero <N> --diretorio-saida <dir>`: faz checkout da branch base (ou branch da PR existente em caso de `/ai-fix`), identifica `croqui_id`, gera o pacote *Warm-Start* completo e salva a captura de tela localmente.
  3. `validar-e-publicar --numero <N> --croqui-id <id> --titulo-pr <...> --resumo <...> [--autorizado-ai-fix]`: executa Hard Jail + SPDX + compilação `deploy_generated` + Guarda Determinística de Mudança Maior contra `HEAD`/`origin/main`; se bloqueado ou inválido, restaura `database/<id>/` (ou devolve erro estruturado para autocorreção); se aprovado, configura identidade Git do `aresta-climb-bot[bot]`, faz commit `-s` (`Fixes #<N>`), push em `ai-fix/issue-<N>` (ou branch da PR), abre/atualiza PR, comenta e aplica label `ia:pr-aberta`.
  4. `marcar-aguardando-humano --numero <N> --motivo <...> [--croqui-id <id>]`: restaura alterações locais se houver, publica comentário claro orientando `/ai-fix` e aplica label `ia:aguardando-humano`.
- **Alternativa descartada**: Deixar o agente executar comandos `git`/`gh` soltos sem a CLI de guarda. Manter a CLI determinística garante que nenhuma PR seja aberta violando o Hard Jail, o SPDX `ODbL-1.0` ou a Guarda de Mudança Maior.

### 4. Rigor na abertura de Draft PR pela Trilha 2 (`investigacao-bugs-producao`)
- **Escolha**: A skill instrui o Gemini 4 Neon a sempre puxar o contexto completo no **Sentry MCP** (quando houver link do Sentry) e ler screenshot/código; abrir **Draft PR** (`draft=true`) apenas se for bug/defeito, não tocar em contratos de `aresta_api` e passar integralmente nos testes TDD locais no container Linux remoto; para sugestões de funcionalidade nova (`feedback:sugestao` ou pedido de feature em `feedback:app`), contratos compartilhados ou bugs que exijam hardware/build iOS nativo, o agente comenta apenas a pré-análise/diagnóstico estruturado e aplica `ia:investigado`.

### 5. Ambientes remotos `.agents/environment.json` nos 5 repositórios
- **Escolha**: Cada repositório declara `.agents/environment.json` executando `git submodule update --init --recursive` + instalação rápida de suas dependências de teste em Linux (Python + Qt Headless no `aresta_db`; Flutter SDK + `pub get` no `aresta_app` e `fixalog`; Deno + Node no `aresta_backend`; Node/npm no `arestaclimb.com`).

## Risks / Trade-offs

- **[Latência de até 6h entre abertura de feedback e PR no `aresta_db`]** $\rightarrow$ Mitigado pela disponibilidade imediata do botão **`Run Now`** no painel Automations (Web/Mobile/Desktop) e do slash command `/triagem-de-feedbacks` para disparo sob demanda em segundos.
- **[Expiração do Installation Token de 1h em rodadas longas]** $\rightarrow$ Mitigado emitindo um token novo downscoped por operação/repositório a partir das 3 variáveis `ARESTA_CLIMB_BOT_GITHUB_APP_*` configuradas nos Remote Agents.
- **[Conflito de permissões de labels novas `ia:*` no GitHub]** $\rightarrow$ Mitigado fazendo o `triagem_github_bot.py` garantir a criação idempotente (com paleta padronizada de cores) das labels `ia:pr-aberta`, `ia:investigado` e `ia:aguardando-humano` antes de aplicá-las.
- **[Clonagem sem submódulos no Remote Agents]** $\rightarrow$ Mitigado garantindo `git submodule update --init --recursive` no `.agents/environment.json` de cada repo e orientando anexar `aresta_api` no Projeto Remoto 2.

## Migration Plan

1. **Etapa 1 (`aresta_api`)**: Implementar `src/triagem_github_bot.py` (+ `_fake.py`, `_test.py`, 100% cobertura, `mypy --strict`, `ruff`), adicionar `skills/investigacao-bugs-producao/SKILL.md`, abrir PR, aguardar CI verde e mesclar na `main`.
2. **Etapa 2 (`aresta_db`)**: Atualizar submódulo `aresta_api`, refatorar `serving/agente_feedback/` e `serving/resolver_feedback_ia.py`, criar `.agents/skills/triagem-de-feedbacks/SKILL.md`, `.agents/environment.json` e `docs/guia_automacoes_triagem_antigravity.md`, remover `.github/workflows/ai-feedback-solver.yml`, `cliente_gemini_feedback*.py` e `docs/guia_configuracao_ai_studio_feedback.md`, validar 100% de cobertura/`ruff`/`pytest`, arquivar a change OpenSpec, abrir PR, aguardar CI verde e mesclar na `main`.
3. **Etapa 3 (`aresta_app`, `fixalog`, `aresta_backend`, `arestaclimb.com`)**: Em worktrees limpos a partir de `origin/main`, atualizar o submódulo `aresta_api` para o commit da Etapa 1 e adicionar `.agents/environment.json`, abrir PR em cada repositório, aguardar CI verde e mesclar.
4. **Etapa 4 (Painel `antigravity.google.com`)**: Guia operacional passo a passo documentado para o mantenedor criar os 2 Projetos Remotos, colar as 3 variáveis do `Aresta Climb Bot`, conectar o plugin Sentry e ativar as 2 Automations.
