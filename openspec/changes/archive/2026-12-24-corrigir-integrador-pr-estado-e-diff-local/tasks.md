# Tasks

## 1. Estado ao vivo da PR e idempotência na biblioteca do integrador (TDD)

- [x] 1.1 Atualizar `InfoPullRequest`, `EstadoMergePullRequest`, `ClienteGhIntegrador` e `ClienteGhIntegradorFake` (e seus testes espelhados em `serving/cliente_gh_integrador_fake_test.py` e `serving/integrador_pr_lib_test.py`) para incluir `estado` (`state`) e `rascunho` (`isDraft`), validando o ciclo Red-Green com `uv run pytest serving/cliente_gh_integrador_fake_test.py serving/integrador_pr_lib_test.py`.
- [x] 1.2 Evoluir `validar_gatilho_integracao` (consolidando a exportação de `branch`, `base_branch` e `pr_number` e removendo o subcomando redundante `obter-info`) para ignorar PR `CLOSED`/`MERGED` (`autorizado=false`, saída `0`), recusar PR `Draft` (`autorizado=false`, saída `10`) e autorizar apenas PR `OPEN` não-draft, verificando via `uv run pytest serving/integrador_pr_lib_test.py`.
- [x] 1.3 Atualizar `realizar_merge_com_ressincronizacao` para encerrar com `0` quando a PR já estiver `MERGED` e retornar `10` quando estiver `CLOSED`, verificando os comportamentos em `serving/integrador_pr_lib_test.py`.

## 2. Cálculo local determinístico de pastas alteradas via Git 3-dot (TDD)

- [x] 2.1 Implementar `obter_pastas_alteradas_pr` e o subcomando CLI `arquivos-alterados` (sem exigir `--repo`) em `serving/integrador_pr_lib.py` usando `git fetch --no-tags [--filter=blob:none]` e `git diff --name-only --no-renames -z origin/<base>...<ref_head> -- <prefixo>`, verificando em `serving/integrador_pr_lib_test.py` com repositórios Git reais em `tmp_path` (profundidade 2, múltiplos commits, avanço concorrente da base, merge intermediário, UTF-8/espaços, renomeação `--no-renames`, ignorar `database/README.md`, flag `--sem-blobs`, `--head-ref` explícito e diff vazio).

## 3. Atualização dos workflows de PR e testes de contrato

- [x] 3.1 Atualizar `.github/workflows/pr-integrator.yml` com filtro `state == 'open'` no `if:` do job, `concurrency` no nível do job (`cancel-in-progress: false`), consolidação do passo confiável `validar-gatilho` (com sentinela `[VALIDACAO_PR]` para `Draft` e `[ERRO_INTERNO_CI]`, removendo o bash `Obter Informações do PR`) e substituição de `tj-actions/changed-files@v47` por `arquivos-alterados`, verificando via `tests/workflow_pr_integrator_dco_test.py`.
- [x] 3.2 Atualizar `.github/workflows/pr-db-validator.yml` para `fetch-depth: 0` no `sparse-checkout` e substituir `tj-actions/changed-files@v47` por `arquivos-alterados --base-branch ... --head-ref ... --sem-blobs`, garantindo ausência total de `tj-actions` no repositório via `tests/workflow_pr_code_validator_test.py`.

## 4. Verificação integral de qualidade e cobertura

- [x] 4.1 Executar a suíte de testes afetada com verificação de 100% de cobertura em `serving/integrador_pr_lib.py` e `serving/cliente_gh_integrador_fake.py`, além de `uv run ruff check .`, `uv run ruff format --check .` e `uv run mypy` nos módulos alterados, confirmando zero falhas e zero linhas descobertas.

## Workflow follow-up

- Sincronizar o delta da spec `ci-cd-workflow-pr` e arquivar a mudança OpenSpec via `openspec-archive-change`.
- Commitar com DCO (`-s`), fazer push da branch, abrir PR fechando `#155`, aguardar validações de CI e realizar o merge.
