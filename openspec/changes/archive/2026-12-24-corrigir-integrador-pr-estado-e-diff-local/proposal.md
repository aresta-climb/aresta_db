# Proposal

## Why

O workflow `Integrador de Pull Requests` gerou incidentes críticos `P0` na issue `#155` (execuções `51235844094` na PR `#153` e `51500955112` na PR `#156`, além da ocorrência histórica `37410205677`) porque tenta processar eventos `/approve` ou `pull_request_review` em Pull Requests que já foram fechadas ou mergeadas (com branch base ou branch head já deletadas), além de não serializar aprovações concorrentes na mesma PR. Adicionalmente, ambos os workflows de PR (`pr-integrator.yml` e `pr-db-validator.yml`) ainda dependem da action externa `tj-actions/changed-files@v47` (tag mutável com risco de *supply-chain* e bug de diff 2-dot em eventos `issue_comment`).

> **Governança (Princípio XI do `AGENTS.md`):** Dispensa explícita de PEA — trata-se de correção de bug de CI/CD e endurecimento interno de confiabilidade/segurança sem introdução de funcionalidade de produto nem alteração de contrato em `aresta_api`.

## What Changes

- **Filtro de estado e fila por PR em `.github/workflows/pr-integrator.yml`**:
  - Restringir o `if:` do job `integrate` para aceitar apenas Pull Requests com `state == 'open'` (tanto em `pull_request_review` quanto em `issue_comment`).
  - Adicionar `concurrency` no nível do job (`pr-integrator-<PR>`, `cancel-in-progress: false`) para serializar aprovações concorrentes sem permitir que comentários comuns interfiram na fila.
  - Consolidar a validação de gatilho e a obtenção de metadados ao vivo da PR no código confiável da `main` (`.integrador-confiavel/serving/integrador_pr_lib.py`), eliminando a etapa em bash cru `Obter Informações do PR`.
  - Tratar PR já `CLOSED`/`MERGED` na consulta ao vivo como encerramento idempotente (`autorizado=false`, saída `0`, sem alerta `P0`) e PR em modo `Draft` como recusa legítima `[VALIDACAO_PR]` (código `10`).
- **Idempotência durante o merge em `serving/integrador_pr_lib.py`**:
  - Incluir o estado da PR (`state`) em `EstadoMergePullRequest` e em `realizar_merge_com_ressincronizacao`, retornando `0` se a PR já tiver sido `MERGED` durante a execução e `10` (`CODIGO_SAIDA_RECUSA_VALIDACAO`) se tiver sido fechada (`CLOSED`), evitando falsos incidentes `[ERRO_INTERNO_CI]`.
- **Remoção completa de `tj-actions/changed-files@v47` em `.github/workflows/pr-integrator.yml` e `.github/workflows/pr-db-validator.yml`**:
  - Adicionar `obter_pastas_alteradas_pr` e o subcomando CLI `arquivos-alterados` em `serving/integrador_pr_lib.py`, utilizando Git local com diff de 3 pontos (`origin/<base_branch>...<ref_head>`) e `--no-renames -z`, agrupando pastas alteradas até a profundidade configurada (ignorando arquivos soltos na raiz de `database/`).
  - Atualizar `pr-db-validator.yml` para `fetch-depth: 0` (mantendo `sparse-checkout` com clone parcial sem blobs) e utilizar o mesmo subcomando `arquivos-alterados` contra `github.event.pull_request.head.sha`.
- **Atualização de Fakes e testes de contrato**:
  - Atualizar `serving/cliente_gh_integrador_fake.py`, `serving/cliente_gh_integrador_fake_test.py`, `serving/integrador_pr_lib_test.py`, `tests/workflow_pr_integrator_dco_test.py` e `tests/workflow_pr_code_validator_test.py` mantendo 100% de cobertura comportamental.

## Capabilities

### New Capabilities

*(Nenhuma nova capacidade de produto introduzida.)*

### Modified Capabilities

- `ci-cd-workflow-pr`: exige proteção contra disparo e corrida em Pull Requests já encerradas (`CLOSED`/`MERGED`) ou em rascunho (`Draft`), serialização de concorrência por PR no integrador e cálculo determinístico local de pastas alteradas em `database/` via Git 3-dot em `pr-integrator.yml` e `pr-db-validator.yml` sem dependência de `tj-actions/changed-files`.

## Impact

- `.github/workflows/pr-integrator.yml`
- `.github/workflows/pr-db-validator.yml`
- `serving/integrador_pr_lib.py`
- `serving/integrador_pr_lib_test.py`
- `serving/cliente_gh_integrador_fake.py`
- `serving/cliente_gh_integrador_fake_test.py`
- `tests/workflow_pr_integrator_dco_test.py`
- `tests/workflow_pr_code_validator_test.py`
