# Guia de Configuração: Automações Remotas de Triagem no Google Antigravity

Este documento descreve como configurar e operar as duas **Scheduled Automations em Remote Agents** no **Google Antigravity** (`antigravity.google.com`) que substituem integralmente o antigo workflow do GitHub Actions + Google AI Studio (`GEMINI_API_KEY`).

---

## 1. Visão Geral das Duas Automações na Nuvem

| Parâmetro | Automation 1: `triagem-de-feedbacks` | Automation 2: `investigacao-bugs-producao` |
|---|---|---|
| **Escopo** | Exclusivamente feedbacks de croqui (`feedback:croqui`), `/ai-fix` e reconciliação de PRs de croqui com conflito ou `ultima_migracao` defasada no `aresta_db` | Bugs reais de produção (`origem:producao`), feedbacks de usuários (`feedback:*` exceto `feedback:croqui` e builds `-dev`), issues manuais sem `origem:dev`/`origem:teste` e `/ai-fix` nos 6 repositórios |
| **Repositórios no Projeto Remoto** | `aresta-climb/aresta_db` | `aresta-climb/aresta_app`, `aresta-climb/aresta_db`, `aresta-climb/fixalog`, `aresta-climb/aresta_backend`, `aresta-climb/arestaclimb.com`, `aresta-climb/umami` e `aresta-climb/aresta_api` |
| **Skill Executada** | `.agents/skills/triagem-de-feedbacks/SKILL.md` (`aresta_db`) | `aresta_api/skills/investigacao-bugs-producao/SKILL.md` *(auto-importada via `.agents/skills.json` e via `aresta_api`)* |
| **Modelo na Aba Automations** | **Flash** (`Gemini 4 Hydrogen`) | **Pro** (`Gemini 4 Neon`) |
| **Agenda (`America/Sao_Paulo`)** | `CRON_TZ=America/Sao_Paulo 0 1,7,13,19 * * *` (`01h, 07h, 13h, 19h` — ou a cada 6h na UI) | `CRON_TZ=America/Sao_Paulo 0 6,18 * * *` (`06h e 18h` — ou a cada 12h na UI) |
| **Teto por Rodada** | Máx. **`5` itens** (`/ai-fix` primeiro $\rightarrow$ `feedback:croqui` FIFO $\rightarrow$ `reconciliacao_pr` FIFO) | Máx. **`2` issues** (`/ai-fix` $\rightarrow$ `P0` $\rightarrow$ `P1` $\rightarrow$ demais FIFO) |
| **Identidade GitHub** | `aresta-climb-triagem[bot]` (sem bypass de `main`) com token efêmero **downscoped** + DCO (`-s`) | `aresta-climb-triagem[bot]` (sem bypass de `main`/`master`) com token efêmero **downscoped** + DCO (`-s`) |
| **Entrega** | PR pronta para `/approve` (`pr-integrator.yml`) ou comentário + `ia:aguardando-humano` | **Draft PR** com TDD verde (sem tocar em `aresta_api`) ou pré-investigação / pré-análise de sugestão PEA + `ia:investigado` |

---

## 2. Credenciais do `Aresta Climb Triagem` nos Projetos Remotos

Em **Settings $\rightarrow$ Environment $\rightarrow$ Environment variables** (global, herdado por ambos os Projetos Remotos) ou em cada projeto (`Project Settings` $\rightarrow$ `Environment` $\rightarrow$ `Environment variables`), cadastre as 3 variáveis do GitHub App dedicado **`Aresta Climb Triagem`** (`aresta-climb-triagem[bot]`, **sem bypass de proteção de branch** — distinto do `aresta-climb-bot` exclusivo do `pr-integrator.yml`):

- `ARESTA_CLIMB_BOT_GITHUB_APP_CLIENT_ID`
- `ARESTA_CLIMB_BOT_GITHUB_APP_PRIVATE_KEY` *(pode colar a PEM inteira ou com `\n` escapados)*
- `ARESTA_CLIMB_BOT_GITHUB_APP_INSTALLATION_ID`

O módulo compartilhado `aresta_api/src/triagem_github_bot.py` assina um JWT RS256 curto e emite um *Installation Token* efêmero de 1 hora com **downscoping estrito** para o repositório alvo (`repositories: [<repo>]`, `permissions: {contents: write, pull_requests: write, issues: write}`). Como quem abre a PR é `aresta-climb-triagem[bot]` (sem permissão de bypass nos Rulesets de `main`), o servidor do GitHub impede fisicamente push direto ou auto-merge na branch principal e mantenedores humanos podem revisar e aprovar as PRs nativamente no GitHub.

---

## 3. Passo a Passo no Painel `antigravity.google.com`

### A. Projeto Remoto 1 — `Aresta DB • Triagem de Feedbacks`
1. Crie um projeto **Remote** e anexe o repositório GitHub **`aresta-climb/aresta_db`**.
2. Em **Project Settings $\rightarrow$ Environment $\rightarrow$ Environment variables**, adicione as 3 variáveis `ARESTA_CLIMB_BOT_GITHUB_APP_*`.
3. O arquivo `.agents/environment.json` do `aresta_db` instalará automaticamente o submódulo `aresta_api`, as bibliotecas Qt Headless e o ambiente `uv` (`editor_headless`).
4. Na aba **Automations**, crie a automação:
   - **Nome:** `Triagem de Feedbacks de Croqui`
   - **Modelo:** `Flash` (*Gemini 4 Hydrogen*)
   - **Schedule:** `CRON_TZ=America/Sao_Paulo 0 1,7,13,19 * * *`
   - **Prompt:**
     ```text
     Execute a skill triagem-de-feedbacks para processar até 5 pendências de feedback:croqui ou /ai-fix no aresta_db usando o Aresta Climb Triagem com downscoping. Se a fila estiver vazia, encerre imediatamente.
     ```
5. Ative a automação e clique em **`Run Now`** para validar a primeira execução ponta a ponta. *(Se a UI web exibir apenas seletores simples de intervalo, escolha a cada 6 horas ou crie a automação com cron customizado usando `/automation` no chat do projeto remoto em `antigravity.google.com/remote`.)*

### B. Projeto Remoto 2 — `Aresta • Investigação de Bugs de Produção`
1. Crie um projeto **Remote** e anexe os repositórios **`aresta-climb/aresta_app`**, **`aresta-climb/aresta_db`**, **`aresta-climb/fixalog`**, **`aresta-climb/aresta_backend`**, **`aresta-climb/arestaclimb.com`**, **`aresta-climb/umami`** e **`aresta-climb/aresta_api`**.
2. Em **Customizations $\rightarrow$ Marketplace**, habilite e autentique o plugin oficial do **Sentry** na organização `aresta-climb`.
3. Em **Project Settings $\rightarrow$ Environment $\rightarrow$ Environment variables**, adicione as 3 variáveis `ARESTA_CLIMB_BOT_GITHUB_APP_*` (caso não tenha cadastrado globalmente).
4. Na aba **Automations**, crie a automação:
   - **Nome:** `Investigação de Bugs de Produção`
   - **Modelo:** `Pro` (*Gemini 4 Neon*)
   - **Schedule:** `CRON_TZ=America/Sao_Paulo 0 6,18 * * *` *(ou a cada 12 horas na UI / via `/automation`)*
   - **Prompt:**
     ```text
     Execute a skill investigacao-bugs-producao para processar até 2 pendências elegíveis de produção, feedbacks reais ou comandos /ai-fix nos 6 repositórios da organização aresta-climb (incluindo umami) usando o Aresta Climb Triagem com downscoping e o MCP do Sentry. Se a fila estiver vazia, encerre imediatamente.
     ```
5. Ative a automação e valide o primeiro ciclo com **`Run Now`**.

---

## 4. Como Forçar o Disparo Sob Demanda e Interagir via `/ai-fix`

- **Botão `Run Now` (1 clique no celular ou PC):** acesse `antigravity.google.com` (ou a aba **Automations** no Antigravity App) e clique em **`Run Now`** na automação desejada para rodar imediatamente sem esperar o próximo horário do cron.
- **Slash Commands no Chat:** em qualquer conversa vinculada ao projeto, execute `/triagem-de-feedbacks` (ou `/triagem-de-feedbacks #142`) e `/investigacao-bugs-producao` (ou `/investigacao-bugs-producao aresta-climb/aresta_app#142`).
- **Comando `/ai-fix <instruções>` em Issues ou PRs:** qualquer mantenedor (`OWNER`, `MEMBER` ou `COLLABORATOR`) pode comentar `/ai-fix <instruções>` em qualquer Issue ou PR dos 6 repositórios. Comentários mais recentes que a última resposta do `aresta-climb-triagem[bot]` entram com **prioridade máxima (`0`)** na rodada seguinte (ou imediatamente via `Run Now`), dispensando a trava de Mudança Maior no `aresta_db` e permitindo forçar reprocessamento até de issues já marcadas com `ia:*` ou `origem:dev`.
- **Aprovação e Merge no `aresta_db`:** o workflow `.github/workflows/pr-integrator.yml` permanece inalterado (autenticado pelo `aresta-climb-bot` exclusivo de integração) — ao comentar `/approve` (ou aprovar via GitHub Review) em uma PR de croqui aberta pelo `aresta-climb-triagem[bot]`, o integrador compila `generated/` e realiza o merge automaticamente.

---

## 5. Máquina de Estados por Labels (`ia:*`)

- `ia:pr-aberta`: Pull Request (ou Draft PR) aberta/atualizada na branch `ai-fix/issue-<N>`.
- `ia:pr-reconciliada`: label de rastreio aplicada a PRs internas de croqui reconciliadas automaticamente com `origin/main` via merge *fast-forward*.
- `ia:investigado`: pré-investigação técnica (ou pré-análise de sugestão de produto/PEA) publicada sem abertura de PR.
- `ia:aguardando-humano`: relato ambíguo, conflito insolúvel, fora de escopo ou bloqueado pela Guarda de Mudança Maior aguardando `/ai-fix`.
