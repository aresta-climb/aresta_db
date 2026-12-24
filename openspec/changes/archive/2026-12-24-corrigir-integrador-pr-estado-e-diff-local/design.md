# Design

## Context

Veja `proposal.md` para a motivação completa da issue `#155`. Em resumo:
- `.github/workflows/pr-integrator.yml` hoje dispara sem checar se a PR está aberta, sem `concurrency`, e com uma etapa `Obter Informações do PR` em bash cru separada do código confiável `serving/integrador_pr_lib.py`.
- Ambos `.github/workflows/pr-integrator.yml` e `.github/workflows/pr-db-validator.yml` usam `tj-actions/changed-files@v47`.
- Em `pr-db-validator.yml`, o validador `serving/pr_db_validator.py` usa `pygit2` para inspecionar `croqui.yaml` diretamente no commit `head.sha`, o que exige que os blobs de `head.sha` estejam materializados no repositório local antes da execução do validador.

## Goals / Non-Goals

**Goals:**
- Eliminar falsos incidentes `P0` quando `/approve`, `/aprovar` ou revisão aprovada ocorrer em PR já `CLOSED` ou `MERGED`, inclusive em janelas de corrida (TOCTOU) e aprovações simultâneas.
- Tratar PRs em rascunho (`Draft`) com recusa explícita `[VALIDACAO_PR]` (código `10`).
- Eliminar completamente `tj-actions/changed-files@v47` de todos os workflows do repositório, substituindo por implementação local em `serving/integrador_pr_lib.py` baseada em Git 3-dot (`origin/<base>...<head>`).
- Manter 100% de cobertura comportamental nos módulos Python e Fakes determinísticos (`AGENTS.md`).

**Non-Goals:**
- Alterar o roteador externo `aresta-alertas-worker` ou a lógica de compilação de `scripts/deploy_generated.py`.
- Suportar push automático em branches de forks externos no integrador (permanece fora do escopo desta correção).

## Decisions

### 1. Filtro de estado em 3 camadas (YAML `if:`, `concurrency` no job e validação ao vivo na `main`)
- **Decisão:**
  1. No `if:` do job `integrate`: exigir `github.event.pull_request.state == 'open'` (para `pull_request_review`) e `github.event.issue.state == 'open'` (para `issue_comment`).
  2. Em `jobs.integrate.concurrency`: configurar `group: pr-integrator-${{ github.event.pull_request.number || github.event.issue.number }}` com `cancel-in-progress: false`.
  3. No passo confiável da `main` (`.integrador-confiavel/serving/integrador_pr_lib.py validar-gatilho`): exigir `--pr` e consultar `gh pr view --json headRefName,baseRefName,state,isDraft` em uma única chamada. Se `state != "OPEN"`, gravar `autorizado=false` e retornar `0`. Se `isDraft == true`, gravar `autorizado=false` e retornar `10` (`CODIGO_SAIDA_RECUSA_VALIDACAO`). Se válido, gravar `autorizado=true`, `branch`, `base_branch` e `pr_number`, eliminando a etapa bash `Obter Informações do PR` e a função/subcomando redundante `obter_informacoes_pr` / `obter-info` (corte limpo, Princípio VIII).
- **Por que `concurrency` no nível do job e não no nível do workflow?** No GitHub Actions, `concurrency` no topo do workflow avalia antes do `if:` do job; comentários comuns ou comentários do `aresta-pr-validator` poderiam derrubar um `/approve` enfileirado. No nível do job, apenas execuções elegíveis entram na fila.
- **Alternativa rejeitada:** Checar apenas `if:` no YAML. Não protege contra TOCTOU quando duas aprovações chegam quase juntas enquanto a PR ainda está `open`.

### 2. Idempotência de estado em `realizar_merge_com_ressincronizacao`
- **Decisão:** Estender `EstadoMergePullRequest` e `obter_estado_merge_pr` para consultar `state,mergeable,mergeStateStatus`. No loop de merge, se `estado == "MERGED"`, encerrar com `0`; se `estado == "CLOSED"`, retornar `CODIGO_SAIDA_RECUSA_VALIDACAO` (`10`).
- **Racional:** Se um humano clicar em Merge ou Close manualmente durante os minutos em que `validar-checks` ou `deploy_generated.py` rodam, o workflow não entra em loop de 10 retries terminando em `[ERRO_INTERNO_CI]`.

### 3. Cálculo local de pastas alteradas (`obter_pastas_alteradas_pr` / `arquivos-alterados`)
- **Decisão:** Implementar `obter_pastas_alteradas_pr(branch_base, diretorio_repo, *, ref_head="HEAD", prefixo="database", profundidade_max=2, sem_blobs=False, caminho_github_output=None)` em `serving/integrador_pr_lib.py` e expor via subcomando CLI `arquivos-alterados` (despachado antes de instanciar `ClienteGhIntegrador`, sem exigir `--repo` nem `GH_TOKEN`).
  - Executa `git fetch --no-tags [--filter=blob:none] origin +refs/heads/<branch_base>:refs/remotes/origin/<branch_base>`.
  - Executa `git -c core.quotepath=false diff --name-only --no-renames -z origin/<branch_base>...<ref_head> -- <prefixo>`.
  - Extrai diretórios pai com exatamente `profundidade_max` segmentos (`len(parts[:-1]) >= profundidade_max`), descartando arquivos soltos na raiz de `database/` (ex.: `database/README.md`), deduplica e ordena.
  - Exporta `any_changed=true|false` e `all_changed_files=<pastas separadas por espaço>` no `GITHUB_OUTPUT`.
- **Diferença entre os dois workflows:**
  - `pr-integrator.yml`: já faz `fetch-depth: 0` na branch da PR; preserva a cópia confiável `.integrador-confiavel/serving` da `main` em `$RUNNER_TEMP/integrador-confiavel/serving` e executa `arquivos-alterados --base-branch "$BASE_BRANCH" --diretorio-repo "$GITHUB_WORKSPACE"` (`ref_head="HEAD"`, `sem_blobs=False`), garantindo compatibilidade imediata inclusive com PRs abertas antes deste ajuste.
  - `pr-db-validator.yml`: atualiza `actions/checkout@v7` para `fetch-depth: 0` mantendo `sparse-checkout` (clone parcial `--filter=blob:none`, baixando apenas o grafo de commits/árvores sem blobs antigos) e chama `arquivos-alterados --base-branch "$BASE_BRANCH" --head-ref "$HEAD_REF" --sem-blobs`. Na etapa subsequente `Extrair Estado Base da Branch Alvo`, mantém o `git fetch --no-tags --depth=1` do `base_ref` e `head.sha` para garantir que os blobs desses dois commits estejam materializados para `git archive` e `pygit2` (`validar_versoes_migracao`).
- **Alternativa rejeitada:** API REST `GET /repos/{owner}/{repo}/pulls/{n}/files`. Possui limite rígido de 3.000 arquivos e exige token/rede extra, enquanto o Git 3-dot local é ilimitado, determinístico e usa o próprio checkout já realizado.

## Risks / Trade-offs

- **[Risco] Checkout parcial (`sparse-checkout` + `fetch-depth: 0`) no `pr-db-validator.yml` e acesso a blobs pelo `pygit2`** → Mitigado mantendo `git fetch --no-tags --depth=1 origin "${{ github.event.pull_request.head.sha }}"` na etapa `Extrair Estado Base da Branch Alvo` logo após o cálculo do diff 3-dot, garantindo que os blobs de `head.sha` estejam no banco de objetos local antes de `pr_db_validator.py` rodar.
- **[Risco] Etapas existentes testadas por nome em `tests/workflow_pr_integrator_dco_test.py`** → Mitigado preservando os nomes canônicos das etapas sentinela já existentes (`[VALIDACAO_PR]` / `[ERRO_INTERNO_CI]`) e adicionando asserções para os novos contratos (`concurrency`, filtro `state == 'open'`, sentinela de `Draft` e ausência de `tj-actions/changed-files`).
- **[Risco] Diferença entre `HEAD` no evento `pull_request` (merge commit sintético) e `head.sha`** → Mitigado passando explicitamente `--head-ref "${{ github.event.pull_request.head.sha }}"` no `pr-db-validator.yml` (que é `HEAD^2`, já presente no grafo de `fetch-depth: 0`), refletindo exatamente o diff da PR.
