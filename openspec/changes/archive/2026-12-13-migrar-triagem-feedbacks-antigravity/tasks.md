# Tasks

## 1. Biblioteca Compartilhada e Skill Transversal em `aresta_api`

- [x] 1.1 Adicionar `pyjwt` e `cryptography` ao `pyproject.toml` de `aresta_api`, atualizar `uv.lock` e verificar a sincronização com `uv sync --frozen`
- [x] 1.2 Implementar em TDD o Fake determinístico `src/triagem_github_bot_fake.py` e seu teste espelhado `src/triagem_github_bot_fake_test.py` cobrindo emissão de token downscoped, listagem de Issues/PRs, comentários, labels e erros HTTP, verificando `uv run pytest src/triagem_github_bot_fake_test.py --cov=src.triagem_github_bot_fake` com 100% de cobertura
- [x] 1.3 Implementar em TDD `src/triagem_github_bot.py` e `src/triagem_github_bot_test.py` cobrindo assinatura JWT RS256 e *downscoping* por repositório (`contents`, `pull_requests`, `issues`), filtros anti-dev (`origem:dev`, `origem:teste`, builds `-dev`), máquina de estados de labels (`ia:pr-aberta`, `ia:investigado`, `ia:aguardando-humano`), detecção de `/ai-fix` de mantenedores e CLI pública, verificando `uv run ruff check .`, `uv run mypy .` e `uv run pytest --cov=src.triagem_github_bot` com 100% de cobertura
- [x] 1.4 Criar a skill compartilhada `skills/investigacao-bugs-producao/SKILL.md` (Gemini 4 Neon, 2x/dia às 06h/18h BRT, máx. 2 issues/rodada, Sentry MCP, Draft PR só com TDD verde sem alterar `aresta_api`, pré-análise de sugestões/PEA sem abrir PR) e atualizar o `README.md` de `aresta_api`, integrando via PR com CI verde na `main` de `aresta_api`

## 2. Corte Limpo do AI Studio e CLI Determinística no `aresta_db`

- [x] 2.1 Atualizar o submódulo `aresta_api` no `aresta_db` para o commit mesclado da Etapa 1 e validar que `uv sync --frozen` resolve as dependências compartilhadas sem erros
- [x] 2.2 Remover os arquivos legados do AI Studio (`.github/workflows/ai-feedback-solver.yml`, `serving/agente_feedback/cliente_gemini_feedback.py`, `cliente_gemini_feedback_fake.py`, `cliente_gemini_feedback_fake_test.py`, `cliente_gemini_feedback_test.py` e `docs/guia_configuracao_ai_studio_feedback.md`) e confirmar ausência de referências a `GEMINI_API_KEY` ou `cliente_gemini_feedback`
- [x] 2.3 Evoluir `serving/agente_feedback/cliente_github_feedback.py` (+ `_fake.py`, `_fake_test.py`, `_test.py`) em TDD para suportar aplicação de labels `ia:*`, listagem de pendências/comentários e integração com o token downscoped do `Aresta Climb Bot`, validando 100% de cobertura em `uv run pytest serving/agente_feedback/cliente_github_feedback*.py`
- [x] 2.4 Refatorar em TDD `serving/agente_feedback/orquestrador_resolucao_feedback.py` (+ `_test.py`) e `serving/resolver_feedback_ia.py` (+ `_test.py`) para os 4 subcomandos determinísticos sem LLM (`listar-pendentes`, `preparar-contexto`, `validar-e-publicar`, `marcar-aguardando-humano`), preservando Hard Jail, SPDX `ODbL-1.0`, compilação Protobuf, Guarda de Mudança Maior e DCO do `aresta-climb-bot[bot]`, validando 100% de cobertura em `uv run pytest serving/agente_feedback/ serving/resolver_feedback_ia_test.py`

## 3. Skill Dedicada, Ambiente Remoto e Documentação no `aresta_db`

- [x] 3.1 Criar `.agents/skills/triagem-de-feedbacks/SKILL.md` (exclusiva para `feedback:croqui` e `/ai-fix`, Gemini 4 Hydrogen, 4x/dia às 01h/07h/13h/19h BRT, máx. 5 issues/rodada) e atualizar `.agents/skills/resolver_feedback_croqui/SKILL.md` para refletir os subcomandos determinísticos
- [x] 3.2 Criar `.agents/environment.json` no `aresta_db` configurando `git submodule update --init --recursive`, libs Qt Headless e `uv sync --frozen --only-group editor_headless`, e criar `docs/guia_automacoes_triagem_antigravity.md` + atualizar `README.md` documentando as 2 Cloud Automations e o disparo manual via `Run Now` / slash commands

## 4. Propagação Multi-Repositório e Validação Integrada

- [x] 4.1 Validar integralmente no `aresta_db` com `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest` e `openspec validate --change "migrar-triagem-feedbacks-antigravity"`
- [x] 4.2 Atualizar o submódulo `aresta_api` e adicionar `.agents/environment.json` em worktrees limpos para `aresta_app`, `fixalog`, `aresta_backend` e `arestaclimb.com`, abrindo e mesclando PRs com CI verde nos 4 repositórios

## Workflow follow-up

- Sincronizar a spec delta e arquivar `migrar-triagem-feedbacks-antigravity` no `aresta_db` (`/openspec-archive-change`).
- Abrir PR no `aresta_db` com declaração de Dispensa PEA, aguardar CI verde e realizar merge na `main`.
- Remover todos os worktrees temporários e confirmar sincronização final.
