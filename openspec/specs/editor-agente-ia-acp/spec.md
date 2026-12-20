# editor-agente-ia-acp Specification

## Purpose
Define a integração nativa de assistentes de inteligência artificial embutidos no Editor Aresta por meio do protocolo aberto Agent Client Protocol (ACP) acoplado ao servidor MCP local, incluindo descoberta/instalação verificada pelo ACP Registry, jaula de permissões fail-closed, aquecimento paralelo sem bloqueio da interface, painel lateral de chat, fluxo inicial de PDF na Tela de Abertura, Undo por turno, cancelamento cooperativo e observabilidade sanitizada no Sentry.

## Requirements

### Requirement: Descoberta Local e Instalação Verificada via ACP Registry
O Editor Aresta MUST descobrir agentes ACP instalados localmente, consultar o ACP Registry oficial com cache local destacando o Google Antigravity (`antigravity-acp`), permitir comando customizado e instalar binários oficiais em 1 clique somente após verificação de hash SHA-256 e proteção anti-*path traversal*.

#### Scenario: Instalação em 1 clique com verificação SHA-256 aprovada
- **WHEN** o usuário solicita a instalação de um agente `binary` compatível com a plataforma atual (como `antigravity-acp`) e o arquivo baixado corresponde exatamente ao `sha256` declarado no manifesto do Registry
- **THEN** o sistema extrai/instala o executável de forma segura dentro da pasta de dados do Editor, aplica permissão de execução em sistemas POSIX e registra o agente pronto para conexão

#### Scenario: Rejeição Fail-Fast por divergência de hash SHA-256 ou path traversal
- **WHEN** o arquivo baixado apresenta hash SHA-256 diferente do manifesto ou o arquivo compactado contém caminhos com `..` ou absolutos escapando do diretório destino
- **THEN** o sistema descarta imediatamente o arquivo temporário sem instalar o executável, exibe erro claro ao usuário e reporta a falha sanitizada ao Sentry

#### Scenario: Isolamento estrito no Linux Flatpak
- **WHEN** o Editor executa dentro de um sandbox Flatpak (`/.flatpak-info` presente)
- **THEN** o gestor de agentes MUST operar exclusivamente com binários instalados na pasta gravável interna do Flatpak, sem invocar `flatpak-spawn --host` e sem exigir `--talk-name=org.freedesktop.Flatpak` no manifesto

#### Scenario: Detecção offline independente do ACP Registry
- **WHEN** o computador está sem acesso à internet
- **THEN** o Editor MUST continuar detectando agentes já instalados localmente ou em cache, exibindo estado explícito de indisponibilidade de rede ao tentar baixar catálogo inédito ou novos binários, sem inventar agentes

### Requirement: Cliente ACP Assíncrono com Aquecimento Paralelo e Negociação MCP
O Editor Aresta MUST operar a comunicação ACP (JSON-RPC 2.0 sobre `stdio`), o aquecimento paralelo e operações assíncronas auxiliares do painel exclusivamente em subclasses dedicadas de `QThread` gerenciadas pelo Qt (sem `threading.Thread` emitindo sinais Qt), utilizando slots `@Slot` com conexão `QueuedConnection`, negociando automaticamente o transporte MCP e encerrando cooperativamente com desconexão completa e sem ciclos de referência.

#### Scenario: Aquecimento paralelo e conexão automática ao servidor MCP HTTP
- **WHEN** o Editor abre com um agente ACP configurado que declara `mcpCapabilities.http=true`
- **THEN** o processo do agente é iniciado em segundo plano em `QThread` dedicada sem bloquear a UI thread, recebe `clientCapabilities` com `fs` e `terminal` desabilitados, e cada nova sessão recebe automaticamente o servidor MCP `editor-aresta` em `http://127.0.0.1:<porta>/mcp`

#### Scenario: Negociação automática para ponte stdio quando o agente não suporta MCP HTTP
- **WHEN** o agente ACP declara `mcpCapabilities.http` ausente ou falso durante `initialize`
- **THEN** o cliente ACP configura `mcpServers` na chamada `session/new` apontando para o próprio executável do Editor com `--mcp-bridge` (ou módulo `editor.mcp.bridge` em ambiente de desenvolvimento) via transporte `stdio`

#### Scenario: Tratamento explícito de autenticação ausente ou expirada
- **WHEN** o agente ACP retorna erro de autenticação ausente ou expirada (ex.: conta Google desconectada)
- **THEN** o sistema sinaliza o estado explícito de autenticação necessária na interface oferecendo ação direta para acionar o fluxo oficial de login do agente (`authenticate` / `--login`), sem mascarar o erro

#### Scenario: Encerramento determinístico sem ciclos de referência nem sinais órfãos
- **WHEN** o painel de agente IA é fechado (`closeEvent`) ou o gerenciador/controlador encerra o subsistema ACP
- **THEN** todas as `QThread`s ativas encerram cooperativamente, todos os sinais cross-thread são desconectados, nenhum ciclo de referência impede a liberação imediata de `ClienteAcp`, `GerenciadorAgenteIa` e painéis associados, e o `GerenciadorAgenteIa` criado pelo controlador é desvinculado de `QApplication`

### Requirement: Jaula de Segurança Fail-Closed e Isolamento de Anexos
O cliente ACP do Editor Aresta MUST executar sempre em modo padrão de permissões (proibido `--dangerously-skip-permissions`), com diretório de trabalho (`cwd`) isolado em pasta temporária exclusiva da sessão contendo apenas arquivos explicitamente anexados pelo usuário, aplicando uma política determinística *fail-closed* para todas as requisições `session/request_permission`.

#### Scenario: Auto-aprovação exclusiva de ferramentas reversíveis do Editor e busca web somente-leitura
- **WHEN** o agente solicita permissão para uma ferramenta reversível/leitura do servidor MCP `editor-aresta` da sessão ativa ou para busca web somente-leitura (`search_web`)
- **THEN** a política aprova automaticamente a execução (`allow_once`) para que o fluxo opere sem interrupções

#### Scenario: Confirmação explícita no chat para ações externas irreversíveis do Editor
- **WHEN** o agente solicita permissão para executar `aresta_criar_pull_request` (seja via `call_mcp_tool` com `ToolName="aresta_criar_pull_request"`, prefixo `mcp__editor-aresta__aresta_criar_pull_request` ou nome direto)
- **THEN** o sistema desembrulha o nome real da ferramenta, NÃO aprova automaticamente e exibe um pedido explícito de confirmação no painel do chat aguardando aprovação ou recusa do usuário (selecionando o `optionId` correspondente via `PermissionOption.kind`)

#### Scenario: Bloqueio de cruzamento multi-janela por id_croqui divergente
- **WHEN** o agente vinculado a uma janela com `id_croqui` ativo invoca uma ferramenta do `editor-aresta` passando um `id_croqui` diferente do croqui daquela janela
- **THEN** a política nega automaticamente a permissão para impedir mutação em outra janela aberta

#### Scenario: Bloqueio automático de terminal, escrita direta em disco e outros servidores MCP
- **WHEN** o agente solicita permissão para `run_command`, `write_file`, `edit_file`, ferramentas de browser, servidor MCP de terceiros ou qualquer ferramenta não reconhecida
- **THEN** a política recusa automaticamente (`reject_once` / `deny`) sem executar a operação

#### Scenario: Isolamento de arquivos anexados no chat
- **WHEN** o usuário anexa um PDF, imagem ou trilha GPX no chat
- **THEN** o Editor copia apenas esse arquivo para o diretório temporário isolado da sessão (`cwd` do agente) e remove esse diretório ao encerrar a sessão, impedindo que o agente enxergue outras pastas pessoais do usuário

### Requirement: Painel Lateral de Chat Qt Nativo, Seletor de Modelos, Undo por Turno e Cancelamento Cooperativo
O Editor Aresta MUST oferecer o painel lateral direito `PainelAgenteIa` em widgets Qt nativos (sem `QtWebEngine`), com convite guiado quando desconectado, streaming, anexos multimodais, seletor de modelo, uso de contexto, "Nova conversa", "Parar" (`session/cancel`) e "Desfazer ações deste turno" mantendo o editor livre.

#### Scenario: Operação 100% funcional sem agente configurado e sem internet
- **WHEN** nenhum agente ACP está configurado ou o computador está sem internet
- **THEN** o painel exibe o estado explícito (convite para conectar ou aviso de offline) com botão de configuração/reconexão, enquanto todas as funcionalidades manuais do Editor permanecem 100% operacionais

#### Scenario: Edição livre com botão Desfazer ações deste turno
- **WHEN** o agente executa múltiplas mutações no croqui durante um turno do chat
- **THEN** o usuário permanece livre para navegar e editar na janela, cada mutação do agente entra individualmente no `QUndoStack` (respeitando retenção segura durante salvamento) e a resposta exibe o botão **"Desfazer ações deste turno"**, que reverte as ações do turno até o índice inicial (alertando claramente caso existam edições manuais posteriores intercaladas)

#### Scenario: Cancelamento cooperativo preservando trabalho parcial
- **WHEN** o usuário aciona o botão **"Parar"** no meio de um turno em andamento
- **THEN** o cliente envia `session/cancel` imediatamente, interrompe novas chamadas, preserva as alterações parciais já aplicadas no croqui e exibe botão **"Desfazer alterações parciais"** no chat

### Requirement: Criação de Croqui com IA a partir de PDF na Tela de Abertura com Handoff de Sessão
A `TelaDeCarregamento` MUST oferecer o fluxo **"Criar croqui com IA / a partir de PDF"**, permitindo iniciar uma conversa ACP conectada ao `ServidorMCP` da tela de abertura (inclusive anexando um PDF antes de criar o croqui) e transferindo a sessão ACP ativa e seu histórico visual em memória de forma contínua para o `PainelAgenteIa` da `JanelaPrincipal` assim que o croqui for criado ou aberto.

#### Scenario: Continuidade da conversa após criação do croqui pelo agente
- **WHEN** o usuário inicia o fluxo **"Criar croqui com IA / a partir de PDF"** na `TelaDeCarregamento`, anexa um PDF e o agente cria/abre o croqui via `aresta_criar_novo_croqui`
- **THEN** a `JanelaPrincipal` abre para o novo croqui recebendo a mesma sessão ACP ativa e o histórico da conversa no `PainelAgenteIa` sem reiniciar o agente nem perder o contexto

### Requirement: Observabilidade Obrigatória no Sentry com Sanitização de Privacidade
Toda falha operacional relevante do subsistema ACP (falha de handshake/protocolo, encerramento inesperado do subprocesso, divergência de hash SHA-256, erro de extração ou timeout) MUST ser exibida explicitamente na interface e reportada ao Sentry via `editor/core/telemetria.py`, omitindo rigorosamente conteúdo de prompts, respostas de chat, trechos de PDF, caminhos pessoais e credenciais.

#### Scenario: Reporte sanitizado de crash do subprocesso ACP
- **WHEN** o processo do agente ACP encerra inesperadamente ou falha no handshake/timeout durante uma sessão ativa
- **THEN** o painel exibe aviso explícito com ação **"Reiniciar agente"** e o evento enviado ao Sentry usa `origem="interna_editor"` com exceção sintetizada sem `f_locals`, contendo apenas metadados técnicos seguros (nome do agente, etapa e código de saída), sem qualquer texto de conversa ou token (`ya29.*`, `Bearer`, `sk-*`, `AIza*`, JWT ou GitHub)
