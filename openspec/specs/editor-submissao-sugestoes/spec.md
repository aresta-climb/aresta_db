# editor-submissao-sugestoes Specification

## Purpose
Especificação dos fluxos de colaboração e envio de propostas de mudança do Aresta Editor via Supabase Git Proxy e GitHub API.
## Requirements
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

### Requirement: Push Autenticado para o Supabase Git Proxy
O `ServicoSubmissao` MUST enviar a branch local para a Edge Function `git-proxy` utilizando o protocolo Git Smart HTTP (v2) sobre HTTPS com as credenciais do JWT da sessão ativa e validar explicitamente o status de atualização da referência remota reportado pelo servidor Git.

#### Scenario: Envio de Packfile com JWT Válido
- **WHEN** o comando `push` for executado pelo `pygit2`
- **THEN** o callback de autenticação MUST fornecer o token JWT da sessão ativa para autorização na Edge Function `git-proxy`

#### Scenario: Rejeição de Atualização de Referência no Servidor Git (`push_update_reference`)
- **WHEN** o endpoint `git-receive-pack` responder com HTTP 200 mas reportar falha na criação ou atualização da referência remota (mensagem não nula no callback `push_update_reference`)
- **THEN** o `ServicoSubmissao` MUST capturar o motivo da rejeição, reportar a falha ao Sentry na etapa `push_proxy` com `categoria="git_proxy"` e lançar `ErroSubmissao` imediatamente, interrompendo o fluxo antes de invocar `solicitar_abertura_pr`

#### Scenario: Renovação Silenciosa de Token JWT antes do Push
- **WHEN** o token JWT estiver expirado ou a submissão for iniciada
- **THEN** o sistema MUST tentar renovar silenciosamente o token via `ClienteAuthSupabase.renovar_sessao` antes de disparar o push

#### Scenario: Falha de Renovação de Sessão
- **WHEN** a renovação do token falhar (sessão revogada)
- **THEN** o sistema MUST alertar o usuário sobre a necessidade de reautenticação e orientar o salvamento seguro antes de reabrir o fluxo de login

### Requirement: Abertura e Atualização de Pull Request via Edge Function create-pr
Após a conclusão bem-sucedida do push para o `git-proxy`, o sistema MUST invocar a Edge Function `create-pr` para abrir ou atualizar formalmente a Pull Request no GitHub. Quando disponível, o token OAuth do usuário (`token_usuario_github`) MUST ser utilizado para conferir autoria direta ao usuário no GitHub, mantendo fallback automático para a credencial do bot GitHub App caso o token do usuário não esteja presente ou seja inválido. Caso o servidor rejeite a requisição indicando violação de escopo, os arquivos apontados como inválidos MUST ser detalhados no erro reportado.

#### Scenario: Abertura de Nova Pull Request com Token do Usuário
- **WHEN** o autor estiver autenticado via GitHub e possuir token de acesso com escopo `public_repo`
- **THEN** a Edge Function `create-pr` MUST utilizar o token do usuário para abrir a Pull Request no GitHub, resultando na autoria do usuário com selo do GitHub App (`@usuario via editor-aresta[bot]`)

#### Scenario: Abertura de Pull Request com Fallback para o Bot
- **WHEN** o autor estiver autenticado por e-mail ou o token OAuth do usuário for inválido/expirado
- **THEN** a Edge Function `create-pr` MUST criar a Pull Request utilizando as credenciais da instalação do GitHub App (`editor-aresta[bot]`)

#### Scenario: Atualização de Pull Request Existente
- **WHEN** o croqui experimental já possuir `pull_request_branch` aberta pelo mesmo autor
- **THEN** o sistema MUST reutilizar a mesma branch no push, dispensando a criação de nova PR e notificando o autor sobre a atualização

#### Scenario: Recuperação de PR Fechada ou Aceita (Merged)
- **WHEN** a PR anterior vinculada ao croqui estiver fechada ou mesclada no GitHub
- **THEN** o sistema MUST limpar os metadados antigos de `croqui_experimental.yaml` e criar uma nova branch de sugestão

#### Scenario: Detalhamento Transparente de Arquivos Fora de Escopo Rejeitados
- **WHEN** a Edge Function `create-pr` rejeitar a abertura com HTTP 400 e retornar a lista `arquivos_invalidos`
- **THEN** o `ServicoSubmissao` MUST incluir os caminhos dos arquivos inválidos na mensagem de erro da exceção `ErroSubmissao` para que a interface gráfica apresente claramente a causa do bloqueio ao usuário

### Requirement: Validações Pré-Envio e Resumo na Interface
O editor MUST validar a consistência técnica das alterações antes de disparar operações de rede e apresentar um resumo claro dos arquivos afetados no diálogo de publicação, oferecendo também entrada programática não-bloqueante para o servidor MCP que reutiliza o mesmo fluxo visual de progresso e diálogo final não-modal.

#### Scenario: Bloqueio de Envio com Erros de Compilação
- **WHEN** o croqui experimental contiver erros de compilação ou validação no `croqui.yaml` e o usuário acionar o envio de proposta
- **THEN** o sistema MUST solicitar confirmação explícita do usuário para enviar a proposta com erros para revisão colaborativa; caso cancelado, o envio é bloqueado, mas caso confirmado, o fluxo prossegue

#### Scenario: Detecção de Ausência de Modificações
- **WHEN** o estado do croqui experimental for idêntico à versão `origin/main`
- **THEN** o sistema MUST informar que não há alterações a serem enviadas e encerrar o fluxo sem realizar push

#### Scenario: Resumo de Arquivos no Diálogo de Envio
- **WHEN** o diálogo de submissão for exibido
- **THEN** o diálogo MUST apresentar a contagem e a lista de arquivos a serem enviados (ex: `croqui.yaml` e imagens adicionadas/modificadas)

#### Scenario: Exibição não-modal do diálogo de sucesso no acionamento via MCP
- **WHEN** uma Pull Request é criada ou atualizada com sucesso a partir do acionamento programático do MCP no `PublishController`
- **THEN** o editor MUST exibir `DialogoSucessoPR` em modo não-modal (`show()`) mantendo a janela responsiva e liberando imediatamente o retorno para o chamador MCP

### Requirement: Exigência Fail-Fast de Sessão Autenticada na Submissão
A `TarefaPublicacao` e o `PublishController` MUST exigir uma `SessaoUsuario` autenticada válida com JWT antes de iniciar qualquer operação de commit, push ou abertura de Pull Request, sendo proibido sintetizar sessão anônima de fallback.

#### Scenario: Falha explícita ao tentar publicar sem sessão autenticada
- **WHEN** `TarefaPublicacao` ou o fluxo de publicação (via GUI ou MCP) é acionado sem sessão válida retornada pelo `GerenciadorSessao`
- **THEN** o sistema falha imediatamente reportando erro claro de autenticação necessária, sem criar usuário anônimo fictício e sem disparar push para o Git Proxy

### Requirement: Telemetria de Falhas e Categorização no Sentry
O `ServicoSubmissao` MUST interceptar e reportar ao Sentry qualquer exceção ocorrida durante as etapas de publicação de sugestões (`submeter_sugestao`, `fazer_push_proxy`, `solicitar_abertura_pr`, `criar_commit_sugestao`), associando a categoria taxonômica do erro, o nível de severidade correspondente e o contexto operacional enriquecido antes de propagar a exceção `ErroSubmissao`.

#### Scenario: Falha de Comunicação ou Rejeição no Git Proxy
- **WHEN** ocorrer erro durante o push HTTP para a Edge Function `git-proxy` (ex: HTTP 500, recusa de conexão ou erro no streaming de packfile)
- **THEN** o sistema MUST reportar o erro ao Sentry com `categoria_erro="git_proxy"`, nível `fatal`, tag `etapa="push_proxy"` e detalhes da URL e resposta HTTP sanitizados.

#### Scenario: Falha na Edge Function create-pr ou GitHub API
- **WHEN** a requisição REST para a Edge Function `create-pr` retornar status diferente de 200 ou falhar na comunicação com a API do GitHub
- **THEN** o sistema MUST reportar o erro ao Sentry com `categoria_erro="github_api"`, nível `fatal`, tag `etapa="abertura_pr"` e payload de erro retornado pelo servidor.

#### Scenario: Falha em Operações Git Locais via pygit2
- **WHEN** ocorrer exceção interna no `pygit2` durante criação de branch, indexação de arquivos ou geração de commit assinado
- **THEN** o sistema MUST reportar o erro ao Sentry com `categoria_erro="git_local"`, nível `fatal`, tag `etapa="commit_local"` ou `etapa="preparacao_branch"`.

#### Scenario: Falha de Autenticação ou Expiração de Sessão JWT
- **WHEN** a renovação de tokens falhar devido a sessão revogada ou expirada
- **THEN** o sistema MUST reportar o erro ao Sentry com `categoria_erro="autenticacao"`, nível `error`, tag `etapa="verificacao_auth"`.

#### Scenario: Falha Inesperada Geral
- **WHEN** ocorrer qualquer exceção não categorizada previamente durante a submissão
- **THEN** o sistema MUST reportar o erro ao Sentry com `categoria_erro="inesperado"`, nível `fatal` e stacktrace completo.

### Requirement: Registro Cronológico de Breadcrumbs de Submissão
O `ServicoSubmissao` MUST registrar breadcrumbs estruturados no Sentry a cada transição de progresso no fluxo de publicação, permitindo a reconstrução determinística do caminho percorrido até o ponto de falha.

#### Scenario: Emissão de Breadcrumbs por Etapa Concluída
- **WHEN** o `ServicoSubmissao` avançar nas etapas de autenticação, preparação de branch, sincronização de arquivos, commit, push e abertura de PR
- **THEN** o sistema MUST registrar breadcrumbs sob a categoria `submissao_pr` contendo a porcentagem concluída, a descrição da etapa e metadados contextuais (nome da branch, id do croqui).

#### Scenario: Preservação de Rastreabilidade em Caso de Erro Intermediário
- **WHEN** uma falha ocorrer em uma etapa intermediária (ex: 80% no push)
- **THEN** o relatório de erro no Sentry MUST conter a sequência completa de breadcrumbs registrados até aquele instante.

### Requirement: Resiliência de Telemetria e Proteção de Privacidade
A telemetria de submissão MUST operar de forma silenciosa e resiliente, sem mascarar ou impedir o fluxo normal de apresentação de erros ao usuário em caso de indisponibilidade do Sentry SDK, e aplicando sanitização de privacidade.

#### Scenario: Execução em Ambiente sem Sentry SDK ou sem Conexão
- **WHEN** o módulo `sentry_sdk` não estiver disponível ou a chamada de telemetria falhar
- **THEN** a função de telemetria MUST capturar a falha silenciosamente e permitir que a exceção original `ErroSubmissao` seja emitida para tratamento na interface do usuário.

#### Scenario: Sanitização de Dados Sensíveis e Anexo de Diário
- **WHEN** o relatório de erro de submissão for enviado ao Sentry
- **THEN** o sistema MUST sanitizar caminhos absolutos locais, ocultar tokens de autenticação e anexar os binários anonimizados do diário de comandos recente quando disponíveis.

### Requirement: Comparação e Espelhamento Insensíveis a Diferenças Legadas de EOL em Arquivos Textuais
O `ServicoSubmissao` MUST ignorar diferenças exclusivas de quebras de linha (`CRLF` vs `LF`) ao comparar e espelhar arquivos textuais (`.md`, `.yaml`, `.yml`, `.json`) entre o diretório do croqui experimental e o repositório base local, garantindo que arquivos sem alteração de conteúdo não sejam reportados como modificados nem gerem commits espúrios.

#### Scenario: Detecção de arquivos modificados com diferença apenas de CRLF vs LF
- **WHEN** `obter_arquivos_modificados` comparar um arquivo `.md` ou `.yaml` do croqui experimental (em `LF`) com o arquivo correspondente no repositório base local (com `CRLF` residual, mas mesmo conteúdo textual)
- **THEN** o arquivo NÃO MUST ser incluído na lista de arquivos modificados

#### Scenario: Espelhamento e commit em repositório base
- **WHEN** `sincronizar_arquivos_croqui` espelhar os arquivos do croqui experimental para `database/<id_croqui>/` no repositório base
- **THEN** arquivos textuais cujo conteúdo normalizado em `LF` seja idêntico ao destino NÃO MUST ser considerados alterações de conteúdo, e qualquer arquivo textual escrito no destino MUST estar normalizado em `LF`

### Requirement: Sugestão Sob Demanda de Título e Descrição da PR via Sessão ACP Descartável
Quando a integração ACP estiver habilitada (`acp=True`), o `PublishDialog` MUST oferecer o botão sob demanda **"✨ Gerar com IA"** que solicita a uma sessão ACP descartável e independente em segundo plano (sem interferir na conversa principal do `PainelAgenteIa`) a geração de sugestões de título e descrição da proposta de mudança a partir do resumo dos arquivos modificados, diff textual compacto e histórico recente de comandos, mantendo os campos editáveis e o diálogo 100% funcional sem IA; quando `acp=False` (padrão), o botão **"✨ Gerar com IA"** MUST permanecer oculto e nenhuma fábrica ACP é criada pelo `PublishController`.

#### Scenario: Geração sob demanda preenche título e descrição sem gastar cota automaticamente
- **WHEN** o usuário abre o `PublishDialog` com `acp=True` e agente ACP disponível
- **THEN** nenhuma chamada de IA é disparada automaticamente na abertura
- **AND** quando o usuário clica em **"✨ Gerar com IA"**, o cálculo do diff textual truncado (excluindo binários e caches extensos) e a sessão ACP descartável rodam integralmente em segundo plano (`< 8 ms` na thread principal Qt) e preenchem `edit_titulo` e `edit_descricao` para revisão humana antes do envio

#### Scenario: Fechamento do diálogo cancela geração pendente sem erro em widgets destruídos
- **WHEN** o usuário fecha, cancela ou aceita o `PublishDialog` enquanto a geração por IA está em andamento
- **THEN** o diálogo cancela cooperativamente a sessão ACP descartável e desconecta seus sinais antes de destruir os widgets, evitando qualquer erro de callback tardio

#### Scenario: Falha ou ausência de agente mantém envio manual intacto
- **WHEN** o usuário clica em **"✨ Gerar com IA"** (com `acp=True`) sem agente ACP conectado ou a sessão descartável falha/expira
- **THEN** o diálogo exibe feedback explícito do motivo (e orienta a conectar o agente ou tentar novamente), mantendo `edit_titulo`, `edit_descricao` e o botão **"Enviar Proposta de Mudança"** totalmente utilizáveis manualmente

#### Scenario: Botão Gerar com IA oculto quando ACP está desabilitado
- **WHEN** o `PublishDialog` é aberto com `acp=False`
- **THEN** o botão **"✨ Gerar com IA"** e o rótulo de status de IA MUST permanecer ocultos, exibindo diretamente o formulário de título, descrição e envio da proposta de mudança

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
