## Why

A evolução contínua do schema Protobuf dos croquis (navegação offline, unificação de picos, páginas estruturadas e traduções) expôs quatro lacunas críticas no ecossistema de edição e validação do `aresta_db`, observadas em contribuições reais de escaladores voluntários:

1. **Corrupção silenciosa de formatos futuros**: o `migrador.py` consultava scripts de `base_repo/migracoes/` como fallback e `carregar_pacote_croqui()` hidratava `croqui.yaml` com `ignore_unknown_fields=True` sem verificar `ultima_migracao <= versao_editor`, descartando campos novos em versões antigas do Editor.
2. **Sobrescrita cega em rascunhos antigos**: `ExperimentalWorkspace.obter_commit_base_sha()` lia um `metadados.json` inexistente em vez de `croqui_experimental.yaml`, e `ServicoSubmissao` sempre sobrescrevia `database/<id_croqui>/` sobre a `main` sem tentar mesclar edições concorrentes.
3. **Ausência de reconciliação automática e proteção no retorno**: PRs ancoradas em commits anteriores com conflito ou migração defasada exigiam intervenção manual e corriam risco de rebaixar `ultima_migracao` ou corromper rascunhos antigos na sincronização de retorno.
4. **Alarmes falsos P0 em recusas legítimas de PR e falta de alerta de atraso de release**: falhas esperadas de validação retornavam exit code `1` (indistinguível de exceções Python) e não existia monitor diário para alertar quando a `main` avançava de migração por mais de 24h sem nova tag `editor-v*`.

Esta mudança implementa integralmente o escopo de **`aresta_db`** definido na **PEA-0043** (*Proteção de Versão de Schema, Auto-Merge Seguro de Croquis e Alertas de Release do Editor*), aprovada e integrada na branch `main` de `aresta-climb/aresta_api` (`aresta_api/peas/PEA-0043-protecao-schema-auto-merge-e-alertas-editor.md`, commit `380c38c`), seguindo rigorosamente todos os princípios de `AGENTS.md`.

## What Changes

- **Frente A — Versão de Schema Embutida, Tags `schema-v{N}` e Sincronização Transparente**:
  - **BREAKING (interno)**: `scripts/migrador.py` remove `_obter_caminho_repo_base_fallback()` e o parâmetro legado `provedor_repo_base` de `obter_caminho_migracoes()` (corte limpo, Princípio VIII), passando a resolver estritamente `migracoes/` embutido no pacote ou no repositório em desenvolvimento; expõe `obter_versao_migracao_diretorio()`, `obter_versao_migracao_croqui()` e `ErroSchemaIncompativel`.
  - `editor/core/carregador_croqui.py` valida `ultima_migracao <= versao_editor` em `carregar_pacote_croqui()` antes de migrar ou executar `ParseDict`, com tratamento dedicado em `TarefaInicializacao`, `TarefaCarregamentoCroqui`, `GerenciadorCroquiExperimental` e `TelaDeCarregamento`.
  - Nova biblioteca `scripts/etiquetar_schema_lib.py` (+ `_test.py`) e workflow `.github/workflows/etiquetar-schema-migracao.yml` criando automaticamente tags anotadas `schema-v{N}` apontando para `HEAD^1` quando a `main` eleva a migração.
  - Nova fronteira HTTP injetável `editor/core/cliente_commits_github.py` (+ `_test.py` + `_fake.py` + `_fake_test.py`) e método `GerenciadorSincronizacao.garantir_base_compativel()` em `editor/core/sync.py` (acionado em `TarefaInicializacao`), com caminho transparente via tag `schema-v{N}`, plano B via API de commits + reporte ao Sentry e degradação offline segura (`base_local_preservada` ou `base_incompativel`).
- **Frente B1 — Auto-Merge 3-Way em Memória, `commit_base_sha` e Validação Estrita**:
  - **BREAKING (interno)**: `ExperimentalWorkspace.obter_commit_base_sha()` em `editor/core/workspace.py` passa a ler/gravar `commit_base_sha` exclusivamente em `croqui_experimental.yaml` (removendo leitura obsoleta de `metadados.json`) e ganha `atualizar_commit_base_sha()`.
  - `ServicoSubmissao` (`editor/core/servico_submissao.py`) prioriza a branch local compatível `refs/heads/main`, executa auto-merge 3-way em memória (`repo.merge_trees(base, local, head)`) com fetch raso de `commit_base_sha` para PRs novas e existentes (ancorando em `commit_base` sem tela de conflito quando houver conflito), atualiza `commit_base_sha` e recarrega a UI via `PublishController` / `TarefaPublicacao` quando houver novidades da `main`.
  - `ServicoSubmissao.sincronizar_pr_remota()` verifica `ultima_migracao <= versao_editor` no `commit_remoto.tree` antes de espelhar no disco local (novo `StatusSincronizacao.SCHEMA_INCOMPATIVEL`) e atualiza `commit_base_sha` após merges vindos da `main`.
  - `serving/pr_db_validator.py` endurece `validar_versoes_migracao()` para exigir `isinstance(versao_croqui, int)` (não `bool`) e `versao_croqui == esperada`.
- **Triagem Automática de PRs com Conflito ou Migração Defasada**:
  - `serving/agente_feedback/` (`cliente_github_feedback.py`, `_fake.py`, `orquestrador_resolucao_feedback.py`) e `serving/resolver_feedback_ia.py` expandem `listar-pendentes` para incluir PRs abertas `edicao-*` / `sugestao-*` / `proposta-*` (sem `ia:aguardando-humano`) com `mergeable == "CONFLICTING"` ou `ultima_migracao != esperada` (`motivo_entrada="reconciliacao_pr"`), suportam `validar-e-publicar --reconciliacao-pr` com push estritamente *fast-forward* (sem `--force`), validação de `ultima_migracao == esperada` e aplicação da label de rastreio `ia:pr-reconciliada`.
  - Atualização da skill `.agents/skills/triagem-de-feedbacks/SKILL.md` com o protocolo de reconciliação via `git merge --no-ff --no-commit origin/main`.
- **Frente D1 — Contrato `[VALIDACAO_PR]` / `[ERRO_INTERNO_CI]` e Código de Saída `10`**:
  - `serving/pr_db_validator.py` e `serving/integrador_pr_lib.py` adotam `CODIGO_SAIDA_RECUSA_VALIDACAO = 10` para recusas legítimas previstas (erros de dados/SPDX/migração, checks falhos/pendentes e DCO ausente/falho), reservando `1`/`2` para erros internos ou de invocação.
  - Workflows `.github/workflows/pr-db-validator.yml`, `pr-code-validator.yml` e `pr-integrator.yml` adotam o padrão coletor (`exit 0`) + steps sentinela `"[VALIDACAO_PR] ..."` e `"[ERRO_INTERNO_CI] ..."`.
- **Frente D2 — Monitor Diário de Atraso de Release do Editor (> 24h)**:
  - Nova biblioteca pura `scripts/monitor_release_editor_lib.py` (+ `_test.py`) com ordenação semântica de tags `editor-v*`, cálculo determinístico de atraso via data do primeiro commit que introduziu migração `> versao_tag` e relógio injetável.
  - Novo workflow `.github/workflows/monitor-release-editor.yml` (`schedule` diário às 12h UTC + `push` na `main` em `editor/core/version.py` + `workflow_dispatch`).

## Capabilities

### New Capabilities
- *(nenhuma nova pasta de spec isolada necessária; todas as novas capacidades estendem diretamente as 7 especificações canônicas existentes em `openspec/specs/`)*

### Modified Capabilities
- `protobuf-migrations`: remoção do fallback para `base_repo/migracoes/`, adição de `obter_versao_migracao_diretorio`, `obter_versao_migracao_croqui`, guarda *Fail-Fast* `ErroSchemaIncompativel` em `carregar_pacote_croqui` e geração automática de tags `schema-v{N}`.
- `editor-sincronizacao-git`: adição de `garantir_base_compativel()` no `GerenciadorSincronizacao` com fetch raso da tag `schema-v{N}`, contingência via API de commits + Sentry e preservação/bloqueio offline.
- `editor-submissao-sugestoes`: leitura/escrita canônica de `commit_base_sha` em `croqui_experimental.yaml`, prioridade da branch local compatível `refs/heads/main`, auto-merge 3-way em memória em `ServicoSubmissao` e recarga da UI via `PublishController`.
- `sincronizacao-remota-pr`: guarda de compatibilidade de schema (`StatusSincronizacao.SCHEMA_INCOMPATIVEL`) antes de espelhar alterações remotas e atualização automática de `commit_base_sha` em merges da `main`.
- `agente-ia-resolucao-feedbacks-croqui`: detecção de PRs `edicao-*` / `sugestao-*` / `proposta-*` com conflito ou migração defasada em `listar-pendentes`, validação e publicação de reconciliação com push *fast-forward* sem `--force` e label `ia:pr-reconciliada`.
- `ci-cd-workflow-pr`: igualdade estrita de `ultima_migracao`, código de saída `10` para recusas legítimas e steps sentinela `[VALIDACAO_PR]` / `[ERRO_INTERNO_CI]` nos workflows de PR do `aresta_db`.
- `editor-workflow-release`: monitor diário e pós-release (`monitor-release-editor.yml` e `monitor_release_editor_lib.py`) verificando atraso `> 24h` entre migrações na `main` e última tag semântica `editor-v*`.

## Impact

- **Código e scripts (`aresta_db`)**: `scripts/migrador.py`, `scripts/etiquetar_schema_lib.py`, `scripts/monitor_release_editor_lib.py`, `editor/core/{carregador_croqui,cliente_commits_github,cliente_commits_github_fake,sync,workspace,servico_submissao,croqui_experimental,worker}.py`, `editor/controllers/publish_controller.py`, `editor/legacy_views/tela_de_carregamento.py`, `editor/main.py`, `serving/{pr_db_validator,integrador_pr_lib,resolver_feedback_ia}.py`, `serving/agente_feedback/{cliente_github_feedback,cliente_github_feedback_fake,orquestrador_resolucao_feedback}.py` e respectivos testes espelhados 1:1 (`*_test.py`).
- **Workflows e skills (`aresta_db`)**: `.github/workflows/{etiquetar-schema-migracao,monitor-release-editor,pr-db-validator,pr-code-validator,pr-integrator}.yml` e `.agents/skills/triagem-de-feedbacks/SKILL.md`.
- **Contratos e outros repositórios**: nenhum contrato em `aresta_api` é alterado; a integração cross-repo depende do merge coordenado na ordem `.github#5` → `aresta_db` → `aresta_backend#66`.
- **Orçamento de UI**: todo I/O de Git, HTTP e merge 3-way roda estritamente fora da thread principal Qt (`TarefaInicializacao`, `TarefaCarregamentoCroqui`, `TarefaPublicacao`, `TarefaSincronizacaoPR`), preservando o limite `< 8 ms`.
