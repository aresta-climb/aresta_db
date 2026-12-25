## ADDED Requirements

### Requirement: Sincronização Transparente por Compatibilidade de Schema
O `GerenciadorSincronizacao` SHALL disponibilizar o método `garantir_base_compativel()` (acionado em segundo plano pela `TarefaInicializacao` após `clonar()`, após `fazer_fetch()` e também no modo offline) inspecionando a árvore de `origin/main` antes do checkout forçado para assegurar que a branch local `main` do `base_repo` nunca fique posicionada em schema superior ao suportado pelo Editor.

#### Scenario: Base oficial já compatível com o Editor
- **WHEN** a maior versão de migração na árvore de `origin/main` (ou no `HEAD` local em modo offline) for menor ou igual à versão embutida do Editor
- **THEN** `garantir_base_compativel` SHALL posicionar `main` em `origin/main` (quando online) e retornar `compativel=True` com `origem="main"` sem nenhuma operação de rede extra nem checkout duplo

#### Scenario: Banco à frente do Editor com tag schema-v{N} disponível
- **WHEN** a árvore de `origin/main` apresentar versão superior à versão embutida `N` do Editor e a tag `schema-v{N}` existir no remoto `origin`
- **THEN** `garantir_base_compativel` SHALL executar fetch raso da tag `schema-v{N}` sem antes dar checkout em `origin/main`, posicionar a branch local `main` (com checkout forçado) no commit dessa tag, registrar breadcrumb informativo no Sentry e retornar `compativel=True` com `origem="tag_schema"` de forma transparente ao usuário

#### Scenario: Contingência via API de Commits do GitHub quando a tag schema-v{N} estiver ausente
- **WHEN** a árvore de `origin/main` exceder a versão `N` do Editor e o fetch da tag `schema-v{N}` falhar por ausência no remoto
- **THEN** o sistema SHALL reportar erro explícito ao Sentry (`etapa="tag_schema_ausente"`), consultar o protocolo injetável `ClienteCommitsGithubProtocolo` (com limite de requisições e tratamento explícito de HTTP 403/rate limit) para descobrir o commit pai na linhagem da `main` anterior à primeira migração `> N`, baixar esse commit via fetch raso com refspec explícito e posicionar `main` nele (`compativel=True`, `origem="api_commits_fallback"`)

#### Scenario: Preservação de base local compatível ou bloqueio seguro em falha total offline
- **WHEN** nem a tag `schema-v{N}` nem a API de commits puderem resolver uma base compatível (ex.: modo offline ou erro de rede)
- **THEN** se `base_repo` já possuía um commit anterior compatível (`sha_anterior_compativel` capturado antes do fetch), o sistema SHALL manter/restaurar `main` nesse commit, reportar aviso ao Sentry e retornar `compativel=True` (`origem="base_local_preservada"`)
- **AND** em instalação limpa sem base local compatível, o sistema SHALL reportar erro ao Sentry, retornar `compativel=False` (`origem="base_incompativel"`) e impedir a importação de novos croquis oficiais na `TelaDeCarregamento` mantendo rascunhos locais acessíveis
