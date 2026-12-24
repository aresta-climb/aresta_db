# editor-sincronizacao-git Specification

## Purpose
Especificação dos mecanismos de clonagem, sincronização e resiliência do repositório base Git via biblioteca embarcada `pygit2` no Aresta Editor.
## Requirements
### Requirement: Sincronização Inteligente do Repositório Base
A aplicação MUST garantir que o repositório `aresta-climb/aresta_db` local esteja sincronizado utilizando exclusivamente o remote oficial `origin` (`refs/remotes/origin/main`), removendo remotes legados (`upstream`) ou efêmeros (`proxy`) durante a configuração.

#### Scenario: Usuário sem Permissão de Escrita
- **WHEN** o usuário não tiver permissão de escrita direta no repositório `aresta-climb/aresta_db`
- **THEN** a aplicação MUST sincronizar o repositório local diretamente a partir do remote oficial `origin` sem criar forks e sem configurar o remote `upstream`

#### Scenario: Configuração Unificada em Origin e Limpeza de Remotes Legados
- **WHEN** a aplicação configurar os remotes do repositório base local (`configurar_remotes`)
- **THEN** a aplicação MUST garantir a existência do remote `origin` apontando para a URL oficial do repositório base
- **THEN** caso existam os remotes `upstream` ou `proxy` no repositório local, a aplicação MUST removê-los juntamente com suas referências remotas associadas

#### Scenario: Fetch Exclusivo do Remote Origin
- **WHEN** a aplicação executar a busca de atualizações remotas (`fazer_fetch`)
- **THEN** a aplicação MUST realizar o `fetch` exclusivamente do remote `origin`, atualizando `refs/remotes/origin/main`

#### Scenario: Repositório Privado
- **WHEN** o repositório for privado e o usuário tentar sincronizar
- **THEN** a aplicação MUST injetar o token OAuth2 nas requisições do `pygit2` para permitir o acesso
- **THEN** se o acesso for negado (404/401), a aplicação MUST reportar o erro com instruções de autorização

#### Scenario: Progresso da Sincronização
- **WHEN** uma operação de clone ou pull estiver em andamento
- **THEN** a `TelaDeAbertura` MUST exibir o progresso em tempo real na barra de progresso estilizada

### Requirement: Uso de Biblioteca Git Embarcada
A aplicação MUST realizar operações Git utilizando `pygit2` para evitar dependência do binário `git` no sistema operacional. Adicionalmente, as operações de inicialização, clonagem e sincronização MUST configurar o repositório para habilitar nativamente caminhos longos (`core.longpaths = True`) e desabilitar a conversão automática de quebras de linha (`core.autocrlf = False`) antes do checkout.

#### Scenario: Execução em Máquina Limpa
- **WHEN** o usuário não possuir o binário Git instalado
- **THEN** a aplicação MUST ser capaz de realizar clone e fetch usando a biblioteca nativa embarcada

#### Scenario: Proteção contra Limite de Caracteres no Clone
- **WHEN** a aplicação iniciar a clonagem do repositório base
- **THEN** o sistema MUST inicializar o repositório manualmente e injetar a configuração `core.longpaths = True`
- **THEN** o sistema MUST realizar o `fetch` e `checkout` somente após a configuração ter sido aplicada

#### Scenario: Proteção contra Conversão CRLF no Clone e Checkout
- **WHEN** a aplicação iniciar a clonagem, a sincronização da branch principal do repositório base a partir de `origin/main` ou a inicialização de um repositório de croqui experimental
- **THEN** o sistema MUST configurar explicitamente `core.autocrlf = False` na configuração local do repositório antes do `checkout` sobre o alvo de `origin/main`, garantindo que os arquivos na árvore de trabalho utilizem `LF`

### Requirement: Resiliência e Degradação Graciosa na Sincronização Remota
A aplicação MUST tratar falhas de rede, timeouts de conexão e erros de transporte durante a sincronização remota sem interromper a execução quando o repositório local já existir no disco.

#### Scenario: Falha de Conexão com Base Local Existente
- **WHEN** o comando de `fetch` remoto falhar por timeout, desconexão ou falha de canal seguro e o repositório local já estiver presente
- **THEN** a aplicação MUST suprimir o encerramento do processo
- **THEN** a aplicação MUST emitir um aviso informativo de operação em modo offline e continuar a inicialização

#### Scenario: Tratamento de Credenciais em Repositório Público
- **WHEN** o usuário realizar clone ou fetch no repositório base público
- **THEN** a aplicação MUST abster-se de injetar tokens de autorização de usuário propensos a expiração
- **THEN** caso a biblioteca subjacente consulte o callback de credenciais sem token disponível, o sistema MUST sinalizar `Passthrough` em vez de retornar valor nulo

#### Scenario: Diagnóstico Legível de Falhas do Git
- **WHEN** o motor Git nativo reportar um erro genérico com mensagem vazia ou "no error" decorrente de esgotamento de tentativas no Windows
- **THEN** a biblioteca de sincronização MUST traduzir a exceção para um `ErroSincronizacaoGit` com mensagem clara indicando tempo limite esgotado ou falha de conexão de rede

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


