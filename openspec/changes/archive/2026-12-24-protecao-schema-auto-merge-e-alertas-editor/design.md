## Context

Esta especificação técnica detalha a implementação no repositório `aresta_db` da **PEA-0043** (*Proteção de Versão de Schema, Auto-Merge Seguro de Croquis e Alertas de Release do Editor*), aprovada na `main` de `aresta_api` (`380c38c`) e complementada pelo seu anexo técnico (`anexos/PEA-0043-anexo-tecnico.md`). As partes complementares em `aresta-climb/.github` (PR #5, CI verde) e `aresta-climb/aresta_backend` (PR #66, CI verde) já estão abertas e alinhadas ao mesmo contrato cross-repositório (`[VALIDACAO_PR]` / `[ERRO_INTERNO_CI]` e `monitor-release-editor.yml`).

O design respeita integralmente os 12 Princípios de Engenharia de `AGENTS.md`: português brasileiro estrito, modularidade *Library-First*, TDD Red-Green-Refactor com espelhamento 1:1 e 100% de cobertura comportamental, zero `MagicMock`/`patch` em código interno (usando repositórios Git reais em `tmp_path` e Fakes determinísticos testados nas fronteiras externas), *Fail-Fast* sem fallbacks silenciosos, observabilidade obrigatória no Sentry e orçamento `< 8 ms` na thread principal Qt.

## Goals / Non-Goals

**Goals:**
- Garantir que o binário do Editor conheça estritamente a sua própria versão de schema embutida (`migracoes/`), bloqueando abertura/importação de croquis em formato futuro (`ErroSchemaIncompativel`) antes de criar pastas ou invocar `ParseDict`.
- Inspecionar a árvore de `origin/main` antes do checkout forçado em `GerenciadorSincronizacao.garantir_base_compativel()` para posicionar `refs/heads/main` no commit compatível (`schema-v{N}` ou plano B via API de commits + Sentry), preservando operação 100% offline.
- Realizar toda verificação pré-publicação, sincronização de PR, auto-merge 3-way em memória e escrita de arquivos do delta exclusivamente em `QThread` (com autosave pausado durante a operação e recarga assíncrona via `TarefaCarregamentoCroqui`), garantindo orçamento `< 8 ms` na thread Qt e zero corrida com `TarefaSalvamento`.
- Exigir estritamente `refs/heads/main` (sem fallbacks para `origin/main`, `HEAD` ou diretório sem `.git`) tanto em `ServicoSubmissao._obter_commit_base()` quanto em `GerenciadorCroquiExperimental.criar_croqui_a_partir_de_oficial()`.
- Garantir que `sincronizar_pr_remota()` valide `SCHEMA_INCOMPATIVEL` antes de qualquer mutação, preserve 100% das edições locais não enviadas via `merge_trees` (inclusive em `resolver_conflito_pr(manter_local=True)` sem diálogo destrutivo na abertura silenciosa) e só atualize `commit_base_sha` quando `parents[1]` pertencer comprovadamente à linhagem da `main` ou tag `schema-v*` (operando *fail-closed* em clones rasos).
- Estender `triagem-de-feedbacks` para reconciliar PRs internas (`edicao-*`/`sugestao-*`/`proposta-*`, excluindo forks) em um único commit de merge *fast-forward* (`git merge --no-ff --no-commit origin/main`, `aplicar_migracoes()`, Hard Jail sobre `PR ∪ origin/main`, verificação de `HEAD^1 == origin/<branch>`, `HEAD^2 == origin/main` e diff restrito a `database/<id>/`).
- Validar `ultima_migracao == esperada` tanto no working tree quanto diretamente em `head.sha`, capturar apenas erros tipados de domínio em `pr_db_validator.py`, e separar recusas legítimas (código `10` → `[VALIDACAO_PR]`) de erros internos (`[ERRO_INTERNO_CI]`) em todos os 3 workflows de PR do `aresta_db` (incluindo conflitos reais no integrador).
- Monitorar diariamente (e no corte de release) divergências de migração > 24h na `main` usando `git log --first-parent --no-renames` contra a última tag semântica estável `editor-v*`.

**Non-Goals:**
- Alterar contratos `.proto`, `.sql` ou OpenAPI em `aresta_api` ou Edge Functions (`create-pr`, `git-proxy`) em `aresta_backend`.
- Introduzir Draft PRs automáticas, diálogos de conflito linha a linha contra a `main` ou banners visuais sobre fila da Microsoft Store.
- Criar tags retroativas `schema-v5`..`schema-v9` no histórico passado.

## Decisions

### 1. Corte limpo no `scripts/migrador.py` e guarda Fail-Fast
- **Decisão**: Remover `_obter_caminho_repo_base_fallback()` e o parâmetro legado `provedor_repo_base` de `obter_caminho_migracoes()`. Quando `sys.frozen` for verdadeiro, exigir `Contents/Resources/migracoes` (macOS) ou `sys._MEIPASS/migracoes`, lançando `FileNotFoundError` se ausente.
- **Funções puras**: `obter_versao_migracao_diretorio(Path) -> int`, `obter_versao_migracao_nomes(Iterable[str]) -> int` e `obter_versao_migracao_croqui(Path) -> int` (rejeitando `bool` e strings não inteiras com `ValueError`; alinhado ao parse em `aplicar_migracoes`).
- **Guarda `ErroSchemaIncompativel(versao_croqui, versao_suportada)`**:
  - Em `carregar_pacote_croqui()`: sempre verificar `if versao_croqui > versao_editor:` (sem pular quando `versao_editor == 0`) antes de `aplicar_migracoes` e `ParseDict`.
  - Em `GerenciadorCroquiExperimental.criar_croqui_a_partir_de_oficial()`: executar a guarda **antes** de `_criar_estrutura_croqui()`.
  - **Telemetria diferenciada**: em `TarefaInicializacao` (Modo Local), `ErroSchemaIncompativel` emite `erro` para a UI sem `reportar_erro(..., fatal=True)`. Em `TarefaCarregamentoCroqui` (`ExperimentalWorkspace`), reporta ao Sentry (`etapa="schema_incompativel_experimental"`) antes de emitir `erro`.

### 2. Etiquetagem `schema-v{N}`, plano B via API de Commits e `garantir_base_compativel()`
- **Workflow `.github/workflows/etiquetar-schema-migracao.yml`**: Acionado em `push` na `main` (`paths: ['migracoes/**']`) e `workflow_dispatch`, usa `--ref-anterior "${{ github.event.before }}"` em eventos `push` (cobrindo pushes multi-commit) com fallback para `HEAD^1` em `workflow_dispatch`. Verifica idempotência local e via `git ls-remote --tags origin` antes de criar e enviar a tag anotada.
- **Fronteira HTTP injetável (`editor/core/cliente_commits_github.py`)**: Consulta `GET /repos/aresta-climb/aresta_db/commits?sha=main&path=migracoes&per_page=30` (timeout `5s`), limita inspeção detalhada a 10 commits, trata HTTP `403` (rate limit) lançando `ErroConsultaCommitsGithub` reportado ao Sentry e devolve `parents[0].sha` do commit na linhagem `main` que primeiro elevou a migração acima de `versao_editor`. Abstraída por `ClienteCommitsGithubProtocolo` com `ClienteCommitsGithubFake` (`_fake.py` + `_fake_test.py`).
- **Sincronização transparente sem checkout duplo (`GerenciadorSincronizacao.garantir_base_compativel`)**:
  - Em `TarefaInicializacao`: captura `sha_anterior_compativel` da branch local `main` **antes** do fetch; o `try/except ErroSincronizacaoGit` envolve apenas `fazer_fetch()`, e `garantir_base_compativel()` roda sempre fora do catch offline (inclusive em modo offline).
  - Inspeciona a árvore de `origin/main` via `pygit2` **antes** do checkout forçado:
    1. Se `versao_alvo <= versao_editor`: checkout único em `origin/main` (`origem="main"`).
    2. Se `versao_alvo > versao_editor`: fetch raso de `schema-v{N}`, peel para `Commit`, checkout forçado em `refs/heads/main`, breadcrumb Sentry (`origem="tag_schema"`).
    3. Se a tag faltar: reporta `tag_schema_ausente` ao Sentry, consulta `ClienteCommitsGithubProtocolo`, faz fetch raso com refspec explícito `+{sha_pai}:refs/remotes/origin/schema-compat` e checkout em `refs/heads/main` (`origem="api_commits_fallback"`).
    4. Em falha total: se `sha_anterior_compativel` existir e for compatível, restaura `refs/heads/main` nele com aviso ao Sentry (`origem="base_local_preservada"`); senão reporta erro ao Sentry e retorna `compativel=False` (`origem="base_incompativel"`), bloqueando apenas "Editar croqui oficial" na `TelaDeCarregamento`.

### 3. `commit_base_sha`, Auto-Merge 3-Way e Sincronização Segura (Zero I/O na UI Thread, Zero Fallbacks)
- **Corte limpo de referências base (Princípio VIII)**:
  - `ServicoSubmissao._obter_commit_base(repo)` exige estritamente `refs/heads/main` (lançando `ErroSubmissao` caso ausente — sem fallback para `origin/main`, que pode estar em schema futuro, nem para `HEAD`, que pode estar em `edicao-*`).
  - `GerenciadorCroquiExperimental._obter_commit_base_sha()` e `criar_croqui_a_partir_de_oficial()` exigem repositório Git válido com `refs/heads/main` em `base_repo` e extraem `database/<id_oficial>` diretamente da árvore de `refs/heads/main` via `pygit2` (sem fallback para leitura crua de pasta sem `.git`; os testes em `croqui_experimental_test.py` são atualizados para usar repositórios Git reais em `tmp_path`).
  - `ExperimentalWorkspace.obter_commit_base_sha()` e `atualizar_commit_base_sha(novo_sha)` operam exclusivamente sobre `croqui_experimental.yaml` (removendo `metadados.json`).
- **Execução 100% em background e serialização com autosave (Princípio IX)**:
  - `JanelaPrincipal` expõe `pausar_operacoes_disco()` / `retomar_operacoes_disco()` (ou coordenação equivalente no `PublishController` / `JanelaPrincipal`): antes de iniciar `TarefaPreVerificacaoPublicacao`, `TarefaPublicacao`, `TarefaSincronizacaoPR` ou `TarefaResolucaoConflitoPR`, pausa o temporizador de auto-salvamento e aguarda qualquer `TarefaSalvamento` ativa concluir; ao término (`sucesso`/`aviso`/`conflito`/`erro`), retoma o auto-salvamento.
  - Todo I/O de rede, Git e escrita incremental em disco (gravando exclusivamente os arquivos adicionados/modificados/removidos do delta em `caminho_database_croqui` e atualizando `croqui_experimental.yaml`) ocorre dentro do worker `QThread` — **zero escrita em disco na thread principal Qt**.
  - Quando houver mudança aplicada em disco (`houve_auto_merge=True` ou `StatusSincronizacao.MESCLADO`), a thread principal Qt dispara recarga assíncrona via `TarefaCarregamentoCroqui` e aplica o `PacoteCroquiCarregado` resultante na interface.
- **Auto-merge 3-way em `ServicoSubmissao._preparar_commit_com_auto_merge()`**:
  - Em `branch_existente`: resolve `commit_tip_pr` a partir da ponta remota sincronizada (`refs/remotes/origin/<branch>` / `refs/heads/<branch>`), fazendo fetch se necessário (nunca recriando branch existente a partir da `main`).
  - Quando `commit_base_sha` diverge de `commit_head`: resolve `repo.get(commit_base_sha)` ou faz fetch raso com refspec explícito (`+{sha}:refs/remotes/origin/base-merge-temp`, `depth=1` em HTTP/HTTPS). Se falhar, reporta ao Sentry (`etapa="fetch_commit_base_auto_merge"`) e lança `ErroSubmissao`.
  - Monta `tree_local` em `pygit2.Index()` isolado sobre `commit_base.tree` e executa `idx_merge = repo.merge_trees(commit_base.tree, tree_local, commit_head.tree)`:
    - **Sem conflitos**: PR nova → commit de 1 pai `[commit_head.id]`; PR existente → commit de merge *fast-forward* com 2 pais `[commit_tip_pr.id, commit_head.id]` (ou 1 pai se já descender de `commit_head`). Grava em `caminho_database_croqui` somente os arquivos que diferiram entre `tree_local` e `tree_final`, atualiza `commit_base_sha` e retorna `houve_auto_merge=True`.
    - **Com conflitos**: descarta `idx_merge` sem tocar no rascunho; PR nova ancora em `[commit_base.id]` com `tree_local`; PR existente commita sobre `[commit_tip_pr.id]` mantendo `commit_base_sha_atualizado=None`, sem tela de conflito.
- **Pré-verificação assíncrona e guarda contra rebaixamento de PR migrada**:
  - `TarefaPreVerificacaoPublicacao(QThread)` executa `_verificador_pr_aberta` e `sincronizar_pr_remota` fora da UI thread.
  - Em `PublishController` (GUI e MCP): `StatusSincronizacao.SCHEMA_INCOMPATIVEL` ou erro na sincronização abortam a publicação imediatamente (com aviso claro e reporte ao Sentry em erros operacionais), nunca sobrescrevendo uma PR já migrada.
- **Preservação de edições locais, guarda precoce e linhagem em `sincronizar_pr_remota()` + `resolver_conflito_pr()`**:
  1. Logo após resolver `commit_remoto`, verifica `ultima_migracao` em `commit_remoto.tree`; se `> versao_editor`, retorna `StatusSincronizacao.SCHEMA_INCOMPATIVEL` imediatamente **antes** de criar branch, mover refs, dar checkout ou tocar em `caminho_database_croqui`.
  2. Monta `tree_rascunho` em memória a partir de `caminho_database_croqui` e usa `commit_ancestral` (`commit_local` ou `repo.get(commit_base_sha)`). Executa `merge_trees(commit_ancestral.tree, tree_rascunho, commit_remoto.tree)`:
     - Sem conflitos: grava apenas o delta em `caminho_database_croqui` (preservando integralmente as edições locais não enviadas) e atualiza a ref local para `commit_remoto`.
     - Com conflitos (ou sem ancestral confiável com divergência): descarta o índice preservando refs e rascunho local 100% intactos e retorna `StatusSincronizacao.CONFLITO`.
  3. **Destino do diálogo binário e `resolver_conflito_pr()`**:
     - Na sincronização silenciosa de abertura (`silencioso=True`), um `CONFLITO` **não** abre `DialogoConflitoSincronizacao` — preserva o rascunho intacto e apenas exibe notificação discreta.
     - Quando acionado explicitamente (botão "Sincronizar" ou resolução de conflito de PR existente), `resolver_conflito_pr(manter_local=...)` executa em `QThread` (com autosave pausado) utilizando **`merge_trees(ancestral.tree, tree_rascunho, commit_remoto.tree, favor=OURS if manter_local else THEIRS)`** (mesclando o rascunho atual do disco, nunca descartando edições não enviadas em favor de `commit_local`!). Com `manter_local=True`, 100% das edições locais pendentes sobrevivem e as novidades não conflitantes do robô são preservadas; grava apenas o delta alterado.
  4. **Linhagem de `commit_base_sha`**: só atualiza `commit_base_sha` quando `len(commit_remoto.parents) >= 2` e `parents[1]` for igual/ancestral de `refs/heads/main` ou `refs/remotes/origin/main` ou apontar para tag `schema-v*`. Em caso negativo (merge interno de PR ou clone raso sem histórico para `descendant_of`), opera *fail-closed* mantendo `commit_base_sha` anterior e registrando breadcrumb no Sentry.
- **Fake testado**: `editor/core/servico_submissao_fake.py` + `_fake_test.py` atualizados integralmente.

### 4. Reconciliação de PRs na Triagem (Protocolo Único e Linear)
- **Detecção (`listar-pendentes`)**: `ClienteGithubFeedback.listar_prs_abertas_croqui()` filtra PRs internas (`head.repo.full_name == repositorio`, exclui forks), branches `edicao-`/`sugestao-`/`proposta-`, sem `ia:aguardando-humano`, usando REST `GET /pulls/{n}` (`em_conflito = (mergeable is False) or (mergeable_state == "dirty")`, ignorando `None`) ou `ultima_migracao != esperada`.
- **Protocolo único sem contradição**:
  1. `git checkout -B <branch> origin/<branch>`
  2. `git merge --no-ff --no-commit origin/main` (mantendo `MERGE_HEAD` ativo; sem commit prévio intermediário)
  3. Executar `aplicar_migracoes()` (quando necessário) e reconciliar via `SessaoEditorHeadless` dentro do próprio merge pendente.
  4. `validar-e-publicar --reconciliacao-pr`:
     - Valida Hard Jail sobre a união `tip da PR ∪ origin/main` (suportando `i18n/`), SPDX `ODbL-1.0`, `ultima_migracao == esperada` e compilação limpa (dispensando Guarda de Mudança Maior).
     - Exige `.git/MERGE_HEAD` presente, realiza `git add -A -- database/<croqui_id>` + `git commit -s`, verifica estritamente `HEAD^1 == origin/<branch>`, `HEAD^2 == origin/main` e `git diff --name-only origin/main HEAD` contido em `database/<croqui_id>/`, e faz `git push origin HEAD:refs/heads/<branch>` sem `--force` nem `--force-with-lease`.
     - Aplica label `ia:pr-reconciliada` via `aplicar_label_rastreio()`.
     - Em `sem_alteracoes` ou falha persistente, garante limpeza de `MERGE_HEAD` (`git merge --abort`) e aplica `ia:aguardando-humano` quando não resolvível automaticamente.

### 5. Contrato `[VALIDACAO_PR]` / `[ERRO_INTERNO_CI]`, Validador Estrito e Monitor 24h
- **Validador (`serving/pr_db_validator.py` + `pr-db-validator.yml`)**:
  - `pr-db-validator.yml` faz fetch de `github.event.pull_request.head.sha` e valida `ultima_migracao == esperada` (`int` não `bool`) tanto no disco quanto no blob `head.sha:database/<id>/croqui.yaml` (bloqueando bypass via `refs/pull/N/merge`).
  - Captura apenas `(ErroValidacaoCompilacao, ErroValidacaoCroqui)` em volta de `deploy()` e `(yaml.YAMLError, UnicodeDecodeError)` na leitura de YAML (exit `10` = `CODIGO_SAIDA_RECUSA_VALIDACAO`); qualquer outra exceção (`ValueError`, `TypeError`, bug interno) propaga com exit `1` → `[ERRO_INTERNO_CI]`.
- **Integrador (`serving/integrador_pr_lib.py` + `pr-integrator.yml`)**:
  - `CODIGO_SAIDA_RECUSA_VALIDACAO = 10` em `aguardar_e_validar_checks_pr()`, `aguardar_check_dco()`, `sincronizar_branch_com_base()` (conflitos reais `restantes`) e `realizar_merge_com_ressincronizacao()` (conflito real).
  - Padrão coletor (`exit 0`) + steps sentinela `"[VALIDACAO_PR] ..."` / `"[ERRO_INTERNO_CI] ..."` nos 3 workflows (`pr-db-validator.yml`, `pr-code-validator.yml`, `pr-integrator.yml`).
- **Monitor 24h (`scripts/monitor_release_editor_lib.py` + `monitor-release-editor.yml`)**:
  - Seleciona a última tag estável `^editor-v(\d+)\.(\d+)\.(\d+)$` (ignorando pré-releases; falha explicitamente exit `1` se ausente), mede atraso via `git log --first-parent --no-renames --diff-filter=A --format=%cI --reverse -- migracoes/<arquivo>` e usa `sparse-checkout-cone-mode: false` no workflow.
- **Documentação**: Atualizar `docs/politica_migracoes.md` e READMEs relevantes com `schema-v{N}`, monitor 24h e código de saída `10` / `[VALIDACAO_PR]`.

## Migration Plan

Ordem imediata de merge cross-repositório (zero janela de falsos P0):
1. `aresta-climb/.github#5`
2. `aresta-climb/aresta_db` (esta mudança)
3. `aresta-climb/aresta_backend#66`
