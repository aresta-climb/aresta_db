## ADDED Requirements

### Requirement: Reconciliação Automática de Pull Requests com Conflito ou Migração Defasada
O fluxo `triagem-de-feedbacks` SHALL detectar Pull Requests abertas internas ao repositório (`edicao-*`, `sugestao-*`, `proposta-*`, excluindo forks) com conflito contra a `main` ou `ultima_migracao` defasada, reconciliando-as por um único commit de merge *fast-forward* sem commits intermediários nem reescrita de histórico.

#### Scenario: Inclusão de PRs conflitantes ou com migração defasada em `listar-pendentes`
- **WHEN** `listar-pendentes --limite 5` for executado e houver vagas após priorizar comandos `/ai-fix` e Issues `feedback:croqui`
- **THEN** o orquestrador SHALL incluir PRs abertas do próprio repositório com branch `edicao-*`, `sugestao-*` ou `proposta-*` (excluindo forks e PRs com label `ia:aguardando-humano`) que estejam em conflito confirmado na API REST (`mergeable is False` ou `mergeable_state == "dirty"`, ignorando `mergeable is None` ainda em cálculo) ou com `ultima_migracao != esperada`, atribuindo `motivo_entrada="reconciliacao_pr"` e `prioridade_ordenacao=2` em ordem FIFO

#### Scenario: Publicação de reconciliação com Hard Jail sobre união, invariantes de merge e push fast-forward
- **WHEN** `validar-e-publicar --reconciliacao-pr` for executado após `git merge --no-ff --no-commit origin/main`, eventual `aplicar_migracoes()` e resolução via `SessaoEditorHeadless` dentro do mesmo merge pendente (`MERGE_HEAD` ativo)
- **THEN** a CLI SHALL validar Hard Jail comparando contra a união dos arquivos da PR e de `origin/main` (permitindo subpastas legítimas da `main` como `i18n/`), cabeçalhos SPDX `ODbL-1.0`, `ultima_migracao == esperada` e compilação limpa via `deploy_generated` (dispensando a Guarda de Mudança Maior)
- **AND** SHALL exigir `MERGE_HEAD` presente, criar o único commit de merge assinado com DCO (`-s`), verificar antes do push que `HEAD^1 == origin/<branch>`, `HEAD^2 == origin/main` e `git diff --name-only origin/main HEAD` está restrito a `database/<croqui_id>/`, realizar `git push origin HEAD:refs/heads/<branch>` estritamente sem `--force` nem `--force-with-lease`, comentar o resumo e aplicar a label de rastreio `ia:pr-reconciliada`

#### Scenario: Escalonamento seguro e limpeza de `MERGE_HEAD` em conflito ambíguo ou falha persistente
- **WHEN** a reconciliação encontrar edições contraditórias no mesmo campo ou entidade, ou falha persistente de validação/sem alterações
- **THEN** o agente/CLI SHALL garantir que nenhum `MERGE_HEAD` residual permaneça pendente entre itens da fila e acionar `marcar-aguardando-humano`, comentando o diagnóstico na PR e aplicando `ia:aguardando-humano` para evitar reprocessamento a cada 6 horas
