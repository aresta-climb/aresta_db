## MODIFIED Requirements

### Requirement: Criação e Assinatura de Commit Local via pygit2
O `ServicoSubmissao` MUST criar ou atualizar branches de proposta a partir da base compatível posicionada estritamente na branch local `refs/heads/main` (lançando `ErroSubmissao` caso `refs/heads/main` esteja ausente, sem fallback para `origin/main` ou `HEAD`), gerar commits assinados com os metadados do autor autenticado (`SessaoUsuario`) restritos estritamente a `database/<id_croqui>/` e preservar o isolamento completo contra arquivos fora de escopo.

#### Scenario: Criação de Nova Branch com Nome Único
- **WHEN** o autor submeter uma nova sugestão para o croqui `<id_croqui>`
- **THEN** o sistema MUST criar uma branch no formato `edicao-<id_croqui>-<uuid8>` ancorada na base compatível determinada a partir de `refs/heads/main`

#### Scenario: Commit Assinado com Nome e E-mail do Autor
- **WHEN** o commit for gerado pelo `pygit2`
- **THEN** a assinatura (`pygit2.Signature`) MUST conter o `nome_completo` e o `email` da `SessaoUsuario` ativa, com mensagem no formato `edicao(<id_croqui>): <titulo>\n\n<descricao>\n\nSigned-off-by: <nome_completo> <<email>>`

#### Scenario: Restrição de Escopo de Arquivos Modificados
- **WHEN** os arquivos do croqui experimental forem sincronizados para o repositório base local
- **THEN** apenas arquivos localizados dentro de `database/<id_croqui>/` (YAMLs, Markdowns e imagens) MUST ser adicionados ao índice do Git

#### Scenario: Isolamento Rígido do Índice contra Arquivos Sujos Fora de Escopo
- **WHEN** o método `criar_commit_sugestao` for chamado para empacotar as alterações locais
- **THEN** o sistema MUST redefinir o índice do repositório (`repo.index`) carregando a árvore limpa do `head_commit` (`read_tree`) antes de adicionar os arquivos do croqui, impedindo que modificações locais em arquivos fora de `database/<id_croqui>/` sejam incluídas no commit gerado

## ADDED Requirements

### Requirement: Leitura, Gravação e Origem Canônica de `commit_base_sha`
O `ExperimentalWorkspace` SHALL ler e atualizar `commit_base_sha` exclusivamente em `croqui_experimental.yaml` (removendo leitura obsoleta de `metadados.json`), e o `GerenciadorCroquiExperimental` SHALL exigir repositório Git válido com `refs/heads/main` em `base_repo` para obter `commit_base_sha` e extrair os arquivos de origem em `criar_croqui_a_partir_de_oficial()`, mesmo quando `HEAD` estiver em uma branch `edicao-*`.

#### Scenario: Recuperação e persistência de `commit_base_sha` em `croqui_experimental.yaml`
- **WHEN** `ExperimentalWorkspace.obter_commit_base_sha()` ou `atualizar_commit_base_sha(novo_sha)` for invocado
- **THEN** o workspace SHALL ler e atualizar o campo `commit_base_sha` diretamente em `croqui_experimental.yaml` sem consultar nem gravar `metadados.json`

#### Scenario: Novo rascunho de croqui oficial sempre parte da árvore de `refs/heads/main`
- **WHEN** `GerenciadorCroquiExperimental.criar_croqui_a_partir_de_oficial()` for executado enquanto o `HEAD` do `base_repo` estiver posicionado em uma branch `edicao-*`
- **THEN** o gerenciador SHALL validar compatibilidade de schema e extrair os arquivos oficiais e o `commit_base_sha` estritamente da árvore de `refs/heads/main` (lançando erro explícito caso o repositório base ou `refs/heads/main` estejam ausentes/corrompidos)

### Requirement: Auto-Merge 3-Way em Memória e Pré-Verificação Assíncrona de Publicação
Ao submeter ou atualizar uma Pull Request, toda operação de rede, Git e escrita de arquivos do delta de auto-merge SHALL executar fora da thread principal Qt (`< 8 ms`), com o auto-salvamento pausado durante a operação para impedir corrida com `TarefaSalvamento`. Quando `commit_base_sha` diferir do `commit_head` compatível em `refs/heads/main`, o `ServicoSubmissao` SHALL executar auto-merge 3-way em memória.

#### Scenario: Auto-merge limpo para nova Pull Request e atualização de Pull Request existente
- **WHEN** o rascunho local e `refs/heads/main` tiverem alterado arquivos ou trechos não conflitantes desde `commit_base_sha`
- **THEN** para PR nova o `ServicoSubmissao` SHALL criar commit de 1 pai `[commit_head.id]` com a árvore mesclada, e para PR existente SHALL resolver `commit_tip_pr` a partir da ponta remota sincronizada da branch e criar commit de merge *fast-forward* com 2 pais `[commit_tip_pr.id, commit_head.id]`
- **AND** o worker em background (com autosave pausado) SHALL gravar no rascunho apenas os arquivos efetivamente alterados pelo merge, atualizar `commit_base_sha` em `croqui_experimental.yaml` e sinalizar `houve_auto_merge=True` para recarga assíncrona da UI

#### Scenario: Conflito no auto-merge preserva o trabalho do autor sem diálogo técnico
- **WHEN** `repo.merge_trees` detectar conflitos entre `tree_local` e `commit_head.tree`
- **THEN** o `ServicoSubmissao` SHALL descartar o índice em memória sem modificar o rascunho local, criar a branch nova ancorada em `commit_base` (ou commitar sobre `commit_tip_pr` em PR existente) preservando o diff limpo do autor e sem exibir tela de conflito

#### Scenario: Falha ao baixar `commit_base_sha` ou erro/incompatibilidade pré-publicação aborta com Sentry
- **WHEN** o fetch raso de `commit_base_sha` falhar, ou a pré-verificação assíncrona detectar `StatusSincronizacao.SCHEMA_INCOMPATIVEL` ou falha de sincronização na branch da PR
- **THEN** o sistema SHALL reportar o erro ao Sentry (nos casos de falha operacional), retomar o autosave e abortar a publicação com mensagem clara ao usuário, sem sobrescrever a `main` nem rebaixar uma PR já migrada
