## Purpose
Define os workflows de automação e validação contínua (CI/CD) para Pull Requests no repositório.

## Requirements

### Requirement: Bot Validator on Pull Requests
O sistema MUST validar Pull Requests que modifiquem `database/`, detectando pastas alteradas localmente via Git 3-dot (`origin/<base_ref>...<head_sha>`) sem `tj-actions/changed-files`, conferindo `ultima_migracao` estritamente na árvore mesclada e em `head.sha`, publicando a prévia no R2 e mantendo comentário único atualizado na PR.

#### Scenario: Pull Request validation succeeds
- **WHEN** um PR for aberto ou um novo commit for adicionado em `database/` e a validação concluir sem erros
- **THEN** o workflow MUST calcular localmente as pastas de croqui alteradas sob `database/` via Git 3-dot (`origin/<base_ref>...<head_sha>`) com histórico de commits disponível (`fetch-depth: 0` no `sparse-checkout`), ignorando arquivos soltos na raiz de `database/`
- **AND** executar a validação de cabeçalhos/licenças, conferir que `ultima_migracao` dos croquis modificados é estritamente igual à versão atual do repositório tanto na árvore de trabalho quanto em `github.event.pull_request.head.sha`, compilar as pastas modificadas e publicar os artefatos compilados e o `resumo.html` em `s3://aresta-serving/pr/<numero_pr>/`
- **AND** remover qualquer comentário anterior do bot na mesma Pull Request identificado pelo marcador invisível `<!-- aresta-pr-validator -->`
- **AND** criar um novo comentário no final da Pull Request contendo o marcador `<!-- aresta-pr-validator -->`, o resumo enxuto de contadores do diff, o código de pareamento (`pr00-0042`), o link direto para abrir no aplicativo (`https://previa.arestaclimb.com/<codigo_pr>`) e o link para o relatório visual completo (`https://previa.arestaclimb.com/resumo/<codigo_pr>`)

#### Scenario: Pull Request validation fails
- **WHEN** um PR introduzir alterações que violem licenças, falhem por exceção tipada de validação de croqui/compilação ou contenham `ultima_migracao` divergente da versão esperada (inclusive quando o merge commit do GitHub herdar a versão da `main` mas `head.sha` ainda estiver em versão anterior)
- **THEN** o validador MUST retornar código de saída dedicado `10` (`CODIGO_SAIDA_RECUSA_VALIDACAO`) e o workflow MUST falhar exclusivamente a etapa prefixada com `[VALIDACAO_PR]` para bloquear o merge sem sobrescrever artefatos no R2
- **AND** remover qualquer comentário anterior do bot identificado por `<!-- aresta-pr-validator -->` e criar um novo comentário no final da Pull Request contendo os erros de validação ou compilação

### Requirement: Limpeza de Artefatos ao Encerrar Pull Request
O sistema MUST remover automaticamente todos os objetos publicados sob o prefixo `pr/<numero_pr>/` no bucket Cloudflare R2 quando a Pull Request for fechada ou mergeada.

#### Scenario: Pull Request é fechada ou mergeada
- **WHEN** o evento `pull_request` com tipo `closed` for disparado para uma Pull Request
- **THEN** o workflow remove em lote todos os objetos existentes sob a chave `pr/<numero_pr>/` no bucket R2 `aresta-serving`

### Requirement: Bot Integrator on Pull Request Approval
O sistema MUST integrar apenas Pull Requests abertas (`OPEN`) e não rascunho após aprovação humana, serializando execuções por PR no nível do job, detectando pastas alteradas localmente via Git 3-dot sem `tj-actions/changed-files`, validando checks e DCO, e executando merge idempotente com commit automático de `generated/` e `database/`.

#### Scenario: Automatic deploy and merge
- **WHEN** um revisor humano aprovar (`Approve`) o Pull Request aberto e pronto para revisão
- **THEN** o workflow MUST validar o gatilho e os metadados ao vivo da PR no código confiável da `main` antes do checkout da branch da PR
- **AND** aguardar até que todas as checagens ativas do PR concluam com sucesso
- **AND** identificar as pastas alteradas em `database/` localmente via `git diff --name-only --no-renames -z origin/<base_branch>...HEAD -- database` (profundidade máxima 2, ignorando arquivos soltos como `database/README.md`) e executar o script `deploy_generated.py` para as pastas alteradas caso haja modificações em `database/`
- **AND** criar um commit no PR incluindo as pastas `generated/` e `database/` (com mensagem contendo `[skip ci]`)
- **AND** verificar se o status check do DCO pós-commit foi concluído e aprovado com sucesso antes de realizar o merge
- **AND** executar o merge automático do PR para a branch `main` se a checagem for bem-sucedida

#### Scenario: Pull Request já fechada ou mergeada é ignorada sem erro com aviso no comentário
- **WHEN** um comentário `/approve` ou `/aprovar` de mantenedor autorizado (`admin`/`write`) ou uma revisão `approved` ocorrer em uma Pull Request já `CLOSED` ou `MERGED`, ou quando a PR for encerrada/mergeada enquanto uma segunda execução aguardava na fila de concorrência
- **THEN** para `pull_request_review`, o filtro `if:` do job MUST ignorar execuções cujo payload já indique estado diferente de `open`
- **AND** para `issue_comment`, a validação confiável da `main` MUST detectar `state != OPEN` na API ao vivo, publicar um comentário na Pull Request pelo bot avisando que ela já está fechada (`CLOSED`) ou integrada (`MERGED`), registrar `autorizado=false` e encerrar com código `0` sem realizar checkout da branch deletada nem abrir incidente `P0`

#### Scenario: Pull Request em rascunho (Draft) é recusada como validação
- **WHEN** um mantenedor comentar `/approve` ou `/aprovar` ou submeter revisão aprovada em uma Pull Request marcada como rascunho (`isDraft == true`)
- **THEN** a validação confiável do gatilho MUST registrar `autorizado=false` e retornar código de saída `10` (`CODIGO_SAIDA_RECUSA_VALIDACAO`)
- **AND** o workflow MUST falhar exclusivamente uma etapa sentinela `[VALIDACAO_PR]` sem disparar `[ERRO_INTERNO_CI]`

#### Scenario: Aprovações concorrentes na mesma Pull Request são serializadas
- **WHEN** duas aprovações chegarem simultaneamente para a mesma Pull Request
- **THEN** o job `integrate` MUST aplicar `concurrency` no nível do job agrupada pelo número da PR com `cancel-in-progress: false`
- **AND** após a primeira execução concluir o merge, a segunda execução MUST verificar o estado ao vivo da PR e encerrar de forma idempotente com código `0`

#### Scenario: Pull Request encerrada durante a execução antes do merge
- **WHEN** a Pull Request for mergeada ou fechada manualmente enquanto o integrador já estiver em execução antes de `realizar-merge`
- **THEN** se o estado ao vivo for `MERGED`, a rotina de merge MUST encerrar de forma idempotente com código `0`
- **AND** se o estado ao vivo for `CLOSED`, a rotina de merge MUST retornar código `10` (`CODIGO_SAIDA_RECUSA_VALIDACAO`) falhando apenas a etapa `[VALIDACAO_PR]`

#### Scenario: Merge blocked on failing or pending DCO
- **WHEN** o revisor humano aprovar o Pull Request mas o status check do DCO falhar ou não concluir com sucesso
- **THEN** o workflow MUST falhar com código de erro diferente de zero e bloquear o merge do Pull Request

#### Scenario: Execution blocked on failing or pending PR checks
- **WHEN** o revisor humano aprovar o Pull Request mas qualquer checagem ativa do PR falhar, for cancelada ou não concluir com sucesso
- **THEN** o workflow MUST abortar imediatamente com código de erro diferente de zero (fail-fast), sem gerar deploy nem realizar o merge do Pull Request

#### Scenario: Bot Bypass of Branch Protections
- **WHEN** o bot integrador tentar fazer push ou merge na branch `main`
- **THEN** ele MUST usar um GitHub App Token autenticado para ignorar regras de proteção (branch protection bypass)

### Requirement: Contrato Determinístico de Código de Saída `10` e Etapas `[VALIDACAO_PR]` / `[ERRO_INTERNO_CI]`
Todos os workflows de Pull Request em `aresta_db` (`pr-db-validator.yml`, `pr-code-validator.yml` e `pr-integrator.yml`) e seus utilitários Python (`serving/pr_db_validator.py` e `serving/integrador_pr_lib.py`) SHALL separar recusas legítimas de PR de erros internos de script, compilador ou infraestrutura utilizando o código de saída `10` e etapas sentinela com os prefixos imutáveis `[VALIDACAO_PR]` e `[ERRO_INTERNO_CI]`.

#### Scenario: Recusa legítima no validador de database, código ou integrador de PR
- **WHEN** `pr_db_validator.py` detectar erro tipado de domínio (`ErroValidacaoCompilacao`, `ErroValidacaoCroqui`), erro de sintaxe YAML/UTF-8, falha SPDX ou divergência de `ultima_migracao`, Ruff/Pytest retornar código `1`, ou `integrador_pr_lib.py` detectar PR em rascunho (`Draft`), PR fechada antes do merge, checks pendentes/falhos, DCO não aprovado ou conflito real de merge contra a branch base
- **THEN** o utilitário Python (ou o step coletor de Ruff/Pytest) SHALL registrar código `10` em `$GITHUB_OUTPUT` encerrando o coletor com `exit 0`
- **AND** o workflow SHALL falhar exclusivamente uma etapa cujo nome inicia por `[VALIDACAO_PR]` (sem disparar `[ERRO_INTERNO_CI]`)

#### Scenario: Erro interno, Traceback ou falha de ferramenta nos workflows de PR
- **WHEN** ocorrer exceção não tratada em Python (exit `1`), incluindo `ValueError`/`TypeError`/erro inesperado dentro de `deploy()` (que NÃO deve ser convertido em código `10`), invocação inválida (exit `2`), erro de ferramenta Ruff (`>= 2`) ou erro de coleta/crash no Pytest (`!= 0` e `!= 1`)
- **THEN** o workflow SHALL falhar uma etapa cujo nome inicia por `[ERRO_INTERNO_CI]` (exit `2`), permitindo que o `aresta-alertas-worker` abra incidente crítico `P0` imediatamente

### Requirement: Validação Contínua de Cobertura de Testes no Workflow `pr-code-validator.yml`
O workflow `.github/workflows/pr-code-validator.yml` SHALL executar o Pytest com coleta de cobertura de linha e branch (`--cov` e `--cov-branch`) sobre todos os pacotes do repositório e validar o relatório JSON resultante contra o baseline de cobertura em modo *ratchet*, mantendo estritamente o contrato de código de saída `10` (`[VALIDACAO_PR]`) para falhas de cobertura e falha de ferramenta/infraestrutura sob `[ERRO_INTERNO_CI]`.

#### Scenario: PR quebra o ratchet de cobertura no CI
- **WHEN** o Pytest passar, mas o validador de cobertura detectar regressão de cobertura, arquivo novo abaixo de 100% de linha ou baseline desatualizado
- **THEN** o coletor SHALL registrar `codigo_saida=10` e falhar exclusivamente a etapa `[VALIDACAO_PR] Cobertura de Testes (Ratchet)` sem disparar `[ERRO_INTERNO_CI]`

#### Scenario: Erro interno ou ausência do relatório JSON de cobertura no CI
- **WHEN** o validador de cobertura falhar com código diferente de `0` e `10` (por exemplo, relatório ausente, JSON corrompido ou exceção inesperada)
- **THEN** o workflow SHALL falhar a etapa `[ERRO_INTERNO_CI]` preservando a observabilidade de incidentes de infraestrutura

