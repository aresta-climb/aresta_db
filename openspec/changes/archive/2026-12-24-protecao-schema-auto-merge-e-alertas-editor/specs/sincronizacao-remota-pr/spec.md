## ADDED Requirements

### Requirement: Preservação de Edições Locais, Guarda de Schema e Atualização Segura de `commit_base_sha` na Sincronização Remota
Em `QThread` (com autosave pausado), `sincronizar_pr_remota()` SHALL validar compatibilidade de schema antes de qualquer mutação, mesclar em 3 vias preservando edições locais pendentes no rascunho (inclusive em `resolver_conflito_pr`) e atualizar `commit_base_sha` somente para ancestrais da `main` ou tags `schema-v*`.

#### Scenario: Bloqueio antes de qualquer mutação quando a branch remota estiver em schema futuro
- **WHEN** `sincronizar_pr_remota` detectar que `database/<id_croqui>/croqui.yaml` no `commit_remoto.tree` declara `ultima_migracao` superior à versão embutida do Editor
- **THEN** o método SHALL retornar `StatusSincronizacao.SCHEMA_INCOMPATIVEL` imediatamente antes de criar/avançar refs locais, executar checkout ou gravar em `caminho_database_croqui`, preservando tanto o `base_repo` quanto o rascunho local intactos
- **AND** a `TarefaSincronizacaoPR` SHALL encaminhar a orientação de atualização como aviso sem recarregar nem sobrescrever o rascunho

#### Scenario: Preservação de edições locais não enviadas na sincronização e na resolução de conflito
- **WHEN** o rascunho local em `caminho_database_croqui` possuir alterações locais não enviadas e a branch remota da PR tiver recebido novos commits
- **THEN** `sincronizar_pr_remota` SHALL executar `merge_trees` em memória entre a árvore do último tip sincronizado (ou `commit_base_sha`), o rascunho local (`tree_rascunho`) e `commit_remoto`, gravando apenas o delta alterado quando não houver conflitos
- **AND** em caso de conflito, SHALL preservar refs e rascunho local intactos retornando `StatusSincronizacao.CONFLITO`; na sincronização silenciosa de abertura, o editor SHALL apenas notificar sem abrir diálogo binário destrutivo, e em `resolver_conflito_pr(manter_local=True)` a mesclagem SHALL usar `merge_trees(ancestral, tree_rascunho, commit_remoto, favor=OURS)` garantindo que 100% das edições locais pendentes sobrevivam junto às novidades não conflitantes do remoto

#### Scenario: Atualização de `commit_base_sha` restrita à linhagem da main
- **WHEN** `sincronizar_pr_remota` concluir mesclagem recebendo um commit remoto com 2 pais (`[pai_pr, pai_candidato]`)
- **THEN** o serviço SHALL atualizar `commit_base_sha` em `croqui_experimental.yaml` e em `ResultadoSincronizacao.commit_base_sha_atualizado` apenas se `pai_candidato` for igual a ou ancestral de `refs/heads/main` / `refs/remotes/origin/main` ou corresponder a uma tag `schema-v*`
- **AND** caso contrário (incluindo merge interno de resolução de conflito ou histórico raso onde `descendant_of` retorne `False`), SHALL operar *fail-closed* mantendo `commit_base_sha` anterior inalterado e registrando breadcrumb no Sentry
