---
name: triagem-de-feedbacks
description: Processa automaticamente a fila de feedbacks de croqui (feedback:croqui), comandos /ai-fix e reconciliação de PRs de croqui com conflito ou migração defasada no aresta_db via Editor Headless, Hard Jail e Aresta Climb Triagem downscoped. Uso exclusivo para croquis.
---

# Triagem de Feedbacks de Croqui (`aresta_db`)

Esta skill é executada exclusivamente pela Scheduled Automation remota **`triagem-de-feedbacks`** no Google Antigravity (**Gemini 4 Hydrogen / `Flash`**, `4x/dia` às `01h, 07h, 13h, 19h` `America/Sao_Paulo`, teto de **`5 issues` por rodada**) ou sob demanda via botão **`Run Now`** e slash command `/triagem-de-feedbacks` (ex.: `/triagem-de-feedbacks` ou `/triagem-de-feedbacks #142`).

**Escopo estrito:** esta skill trata **apenas** feedbacks de croquis (`feedback:croqui`), comandos `/ai-fix` sobre croquis e reconciliação automática de PRs internas de croqui (`edicao-*`, `sugestao-*`, `proposta-*`) com conflito ou `ultima_migracao` defasada no `aresta_db`. Bugs de código do Editor ou de outros repositórios são ignorados aqui (pertencem à skill compartilhada `investigacao-bugs-producao`).

---

## 1. Autenticação Exclusiva via `Aresta Climb Triagem` (Downscoping)

Antes de qualquer chamada Git/GitHub, emita o *Installation Token* efêmero restrito ao repositório `aresta-climb/aresta_db` e configure a identidade Git DCO (`Signed-off-by`) do `aresta-climb-triagem[bot]`:

```bash
export QT_QPA_PLATFORM=offscreen
export GH_TOKEN=$(uv run --directory aresta_api python -m src.triagem_github_bot emitir-token \
  --repositorio aresta-climb/aresta_db \
  --configurar-git .)
git remote set-url origin "https://x-access-token:${GH_TOKEN}@github.com/aresta-climb/aresta_db.git"
```

---

## 2. Fluxo Operacional Determinístico (Máx. 5 Itens por Rodada)

### Passo 1 — Listar Pendências Priorizadas (Saída Rápida se Fila Vazia)
```bash
uv run --no-sync python serving/resolver_feedback_ia.py listar-pendentes --limite 5
```

- Se o usuário passou um número específico (ex.: `/triagem-de-feedbacks #142`), processe diretamente esse número.
- Se `itens` estiver **vazio (`[]`)**, encerre imediatamente no mesmo turno relatando *"Nenhuma pendência de feedback de croqui na fila"* para economizar cota.

### Passo 2 — Processar Cada Item da Fila (em Ordem)
Para cada item (`numero`, `eh_pull_request`, `motivo_entrada`, `instrucao_ai_fix`):

#### Fluxo A — Reconciliação de PR (`motivo_entrada == "reconciliacao_pr"`)
Protocolo linear único (sem commits intermediários pré-merge e estritamente *fast-forward*):
1. **Identificar `<BRANCH_HEAD>` e `<CROQUI_ID>` da PR**:
   ```bash
   gh pr view <NUMERO> --json headRefName,files
   ```
   - Extraia `headRefName` como `<BRANCH_HEAD>` e o diretório `database/<CROQUI_ID>/` alterado em `files` como `<CROQUI_ID>`.
2. **Preparar branch da PR e iniciar merge pendente com `origin/main`**:
   ```bash
   git fetch origin
   git checkout -B <BRANCH_HEAD> origin/<BRANCH_HEAD>
   git merge --no-ff --no-commit origin/main || true
   ```
   - Mantenha `.git/MERGE_HEAD` ativo durante toda a reconciliação.
   - Nunca faça `rebase`, `squash` nem `--force` / `--force-with-lease`.
3. **Resolver conflitos e migrar o croqui dentro do próprio merge pendente**:
   - Inspecione os arquivos em conflito em `database/<CROQUI_ID>/` (`git diff --name-only --diff-filter=U`) preservando todas as edições legítimas do autor da PR combinadas com as atualizações não conflitantes da `main`.
   - Se o conflito for ambíguo (mesmo fato editado com valores contraditórios sem critério objetivo), execute imediatamente `marcar-aguardando-humano` (que executa `git merge --abort` automaticamente e aplica `ia:aguardando-humano`).
   - Aplique as migrações pendentes sobre `database/<CROQUI_ID>/` via `scripts.migrador.aplicar_migracoes` (para garantir `ultima_migracao == esperada`) e valide/finalize via `SessaoEditorHeadless` (`aresta_salvar`).
4. **Validar e Publicar Reconciliação (`--reconciliacao-pr`)**:
   ```bash
   uv run --no-sync python serving/resolver_feedback_ia.py validar-e-publicar \
     --reconciliacao-pr \
     --numero <NUMERO> \
     --croqui-id "<CROQUI_ID>" \
     --titulo-pr "merge(<CROQUI_ID>): reconcilia PR #<NUMERO> com main" \
     --resumo "<resumo objetivo da reconciliação e migração aplicada>"
   ```
   - A CLI valida o Hard Jail sobre a união `tip da PR` e `origin/main` (incluindo `i18n/`), exige `ultima_migracao == esperada`, exige `.git/MERGE_HEAD` presente, realiza um único `git commit -s`, verifica `HEAD^1 == origin/<BRANCH_HEAD>`, `HEAD^2 == origin/main` e `git diff --name-only origin/main HEAD` estritamente dentro de `database/<CROQUI_ID>/`, faz `git push origin HEAD:refs/heads/<BRANCH_HEAD>` (estritamente *fast-forward*) e aplica a label `ia:pr-reconciliada`.
   - Atenção: ao retornar `falha_validacao`, `validar-e-publicar --reconciliacao-pr` executa `git merge --abort` para manter a árvore limpa; portanto, cada nova tentativa de correção (até 2 tentativas) exige refazer `git merge --no-ff --no-commit origin/main || true`. Persistindo a falha ou impossibilidade técnica, execute `marcar-aguardando-humano` (que garante limpeza de `MERGE_HEAD` e aplica `ia:aguardando-humano`).

#### Fluxo B — Feedback de Croqui ou `/ai-fix` (`motivo_entrada != "reconciliacao_pr"`)

1. **Garantir base limpa no Git**:
   - Execute `git fetch origin` e volte para `origin/main` (ou faça checkout da branch da PR existente se `eh_pull_request == true` ou se já existir `origin/ai-fix/issue-<numero>`).
2. **Preparar Contexto *Warm-Start* e Screenshot**:
   ```bash
   uv run --no-sync python serving/resolver_feedback_ia.py preparar-contexto \
     --numero <NUMERO> \
     --diretorio-saida "/tmp/triagem_<NUMERO>" \
     --instrucao-ai-fix "<INSTRUCAO_AI_FIX_SE_HOUVER>"
   ```
   - Se o JSON retornar `status == "croqui_nao_identificado"`, execute o Passo 5 (`marcar-aguardando-humano`) informando que não foi possível identificar um `croqui_id` válido em `database/` e siga para o próximo item.
3. **Analisar Contexto e Screenshot**:
   - Leia `/tmp/triagem_<NUMERO>/warm_start.md` (contém as invariantes de `resolver_feedback_croqui`, o índice completo de `UID`s e a subárvore do setor em foco).
   - Se `caminho_screenshot` não for `null`, inspecione a imagem visualmente via `read_file`.
4. **Avaliar Acionabilidade e Editar via `SessaoEditorHeadless`**:
   - Se o relato for vago, contraditório, pedir desenho de traçados vetoriais do zero sem coordenadas, exigir foto não anexada ou se referir a bug do aplicativo móvel, vá direto ao Passo 5 (`marcar-aguardando-humano`).
   - Caso seja acionável, siga as invariantes da skill `.agents/skills/resolver_feedback_croqui/SKILL.md` (preservar `UID`s usando `aresta_migrar_escalada`, 1 nome por item em `conquistadores`, enums canônicos de `DificuldadeVia`/`DificuldadeBoulder`, nunca marcar `revisado_* = true`, usar `aresta_remover_betas` / `aresta_adicionar_betas_revisao`) aplicando as edições exclusivamente sobre `database/<croqui_id>/` via `SessaoEditorHeadless` (`editor.mcp.sessao_headless.abrir_editor_headless`) e finalizando com `aresta_salvar`.
5. **Validar e Publicar PR (Hard Jail + SPDX + Compilação + Guarda de Mudança Maior)**:
   ```bash
   uv run --no-sync python serving/resolver_feedback_ia.py validar-e-publicar \
     --numero <NUMERO> \
     --croqui-id "<CROQUI_ID>" \
     --titulo-pr "fix(<CROQUI_ID>): <resumo curto em português>" \
     --resumo "<resumo objetivo das edições realizadas>" \
     --diretorio-base-referencia "/tmp/triagem_<NUMERO>/base_referencia/<CROQUI_ID>" \
     $([ "<MOTIVO_ENTRADA>" = "ai_fix" ] && echo "--autorizado-ai-fix")
   ```
   - Se retornar `status == "falha_validacao"`, corrija os erros listados em `erros` e repita `validar-e-publicar` (até 2 tentativas); persistindo o erro, execute `marcar-aguardando-humano` detalhando o erro.
   - Se retornar `status == "confirmacao_necessaria"`, a CLI já reverteu o croqui, comentou o plano na Issue e aplicou `ia:aguardando-humano` — siga para o próximo item.
   - Se retornar `status == "pr_criada"` ou `"pr_atualizada"`, a CLI já commitou com DCO (`-s`), abriu/atualizou a PR e aplicou `ia:pr-aberta` — siga para o próximo item.
6. **Desistência / Aguardando Humano (quando não acionável)**:
   ```bash
   uv run --no-sync python serving/resolver_feedback_ia.py marcar-aguardando-humano \
     --numero <NUMERO> \
     --motivo "<explicação objetiva em português>" \
     --croqui-id "<CROQUI_ID_OU_VAZIO>" \
     --diretorio-base-referencia "/tmp/triagem_<NUMERO>/base_referencia/<CROQUI_ID>"
   ```

Ao final da rodada, garanta que não há merge pendente (`git merge --abort 2>/dev/null || true`), retorne para `origin/main` limpo e apresente um resumo curto com cada item atendido e o respectivo status (`pr_criada`, `pr_atualizada`, `pr_reconciliada`, `confirmacao_necessaria` ou `aguardando_humano`).
