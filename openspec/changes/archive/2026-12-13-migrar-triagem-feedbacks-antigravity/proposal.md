# Proposal

## Why

Atualmente, a resolução automatizada de feedbacks de croqui no `aresta_db` roda em um workflow do GitHub Actions (`ai-feedback-solver.yml`) consumindo a API REST do Google AI Studio (`GEMINI_API_KEY`) por meio de um loop manual de chamadas HTTP (`cliente_gemini_feedback.py` + `orquestrador_resolucao_feedback.py`). Essa arquitetura gera acoplamento desnecessário com o free tier do AI Studio, limita o raciocínio a um loop customizado fora do ecossistema de agentes e impede reaproveitar a cota já paga no **Google Antigravity (Remote Agents)** para manutenção contínua dos repositórios.

Além disso, os demais repositórios do ecossistema (`aresta_app`, `fixalog`, `aresta_backend`, `arestaclimb.com`) ainda não contam com pré-investigação automatizada de bugs reais de produção (filtrando rigorosamente `origem:dev` e `origem:teste`) e feedbacks de usuários com proposição de Draft PRs via `Aresta Climb Bot`.

**Governança PEA — Dispensa Explícita:** Esta mudança tem **dispensa de PEA** (Princípio XII do `AGENTS.md`), pois trata exclusivamente de infraestrutura interna de engenharia/DevOps, automação de triagem de Issues e remoção de workflow legado de CI, sem alterar funcionalidades de produto para o usuário final nem modificar contratos canônicos (`.proto`, `openapi/` ou `sql/`).

## What Changes

- **Corte limpo do sistema legado do AI Studio no `aresta_db`**:
  - Remoção de `.github/workflows/ai-feedback-solver.yml`, `serving/agente_feedback/cliente_gemini_feedback.py` (e respectivos `_fake.py` e testes), `docs/guia_configuracao_ai_studio_feedback.md` e eliminação do loop HTTP de LLM do orquestrador.
- **Refatoração determinística da CLI de feedbacks no `aresta_db` (`serving/resolver_feedback_ia.py` e `serving/agente_feedback/`)**:
  - Transforma o orquestrador em comandos determinísticos sem chamadas de IA (`listar-pendentes`, `preparar-contexto`, `validar-e-publicar`, `marcar-aguardando-humano`) acoplados ao `SessaoEditorHeadless`, preservando integralmente o Hard Jail (`database/<croqui_id>/`), cabeçalhos SPDX `ODbL-1.0`, validação de compilação Protobuf, Guarda Determinística de Mudança Maior e commits DCO (`Signed-off-by`) assinados pelo `aresta-climb-bot[bot]`.
- **Biblioteca compartilhada de autenticação downscoped e fila do `Aresta Climb Bot` em `aresta_api`**:
  - Novo módulo Python `src/triagem_github_bot.py` (+ `_fake.py` e `_test.py` com 100% de cobertura) para emissão de *Installation Token* efêmero com *downscoping* estrito por repositório (`contents: write`, `pull_requests: write`, `issues: write`), máquina de estados de labels (`ia:pr-aberta`, `ia:investigado`, `ia:aguardando-humano`), detecção universal de comandos `/ai-fix` de mantenedores (`OWNER`/`MEMBER`/`COLLABORATOR`) e filtro determinístico anti-dev (`origem:dev`/`origem:teste` e builds `-dev`).
- **Skills oficiais e ambientes remotos (`.agents/environment.json`) para Cloud Automations no Antigravity Remote Agents**:
  - Skill dedicada `aresta_db/.agents/skills/triagem-de-feedbacks/SKILL.md` (Automation 1: Gemini 4 Hydrogen, 4x/dia às 01h/07h/13h/19h BRT, máx. 5 issues/rodada, disparo sob demanda via `Run Now` ou `/triagem-de-feedbacks`).
  - Skill compartilhada `aresta_api/skills/investigacao-bugs-producao/SKILL.md` (importada automaticamente nos 5 repositórios via `.agents/skills.json`; Automation 2: Gemini 4 Neon, 2x/dia às 06h/18h BRT, máx. 2 issues/rodada, pré-investigação com Sentry MCP + Draft PR com TDD apenas quando testes locais passam e sem alterar contratos em `aresta_api`, mais pré-análise de impacto para sugestões de produto sem abrir PR).
  - Configuração de `.agents/environment.json` nos 5 repositórios (`aresta_db`, `aresta_app`, `fixalog`, `aresta_backend`, `arestaclimb.com`) e documentação operacional em `docs/guia_automacoes_triagem_antigravity.md`.

## Capabilities

### New Capabilities
<!-- Nenhuma nova capability separada; a migração evolui integralmente a capability existente de resolução automatizada de feedbacks de croqui. -->

### Modified Capabilities
- `agente-ia-resolucao-feedbacks-croqui`: Substitui o disparo via GitHub Actions + API REST do Google AI Studio (`GEMINI_API_KEY`) pelo modelo orientado a Scheduled Automation remota no Antigravity (`triagem-de-feedbacks` com Gemini 4 Hydrogen 4x/dia + disparo manual `Run Now` / slash command), com fila paginada/limitada por rodada (máx. 5 issues), máquina de estados por labels (`ia:*`), autenticação downscoped do `Aresta Climb Bot` compartilhada via `aresta_api` e CLI determinística de preparação, Hard Jail e publicação de PR.

## Impact

- **Repositório `aresta_api`**: adição de `src/triagem_github_bot.py` (+ `_fake.py`, `_test.py`), dependência leve para assinatura JWT RS256 (`cryptography` / `pyjwt`) e `skills/investigacao-bugs-producao/SKILL.md`.
- **Repositório `aresta_db`**: remoção de `.github/workflows/ai-feedback-solver.yml`, `serving/agente_feedback/cliente_gemini_feedback*.py` e `docs/guia_configuracao_ai_studio_feedback.md`; atualização de `serving/resolver_feedback_ia.py`, `serving/agente_feedback/orquestrador_resolucao_feedback.py`, `serving/agente_feedback/cliente_github_feedback*.py`, `README.md`, `.agents/skills/triagem-de-feedbacks/SKILL.md`, `.agents/environment.json` e `docs/guia_automacoes_triagem_antigravity.md`; preservação intacta de `.github/workflows/pr-integrator.yml`.
- **Repositórios `aresta_app`, `fixalog`, `aresta_backend`, `arestaclimb.com`**: atualização do submódulo `aresta_api` e criação de `.agents/environment.json` para Remote Agents.
