## MODIFIED Requirements

### Requirement: Cliente ACP Assíncrono com Aquecimento Paralelo e Negociação MCP
O Editor Aresta MUST operar a comunicação ACP (`stdio`), o aquecimento paralelo e operações auxiliares do painel exclusivamente em subclasses dedicadas de `QThread` gerenciadas pelo Qt com slots `@Slot` (`QueuedConnection`), lançando subprocessos diretamente com suporte a `creationflags` no Windows acoplados a `acp.connect_to_agent`, encerrando cooperativamente sem ciclos de referência e negociando o transporte MCP.

#### Scenario: Aquecimento paralelo e conexão automática ao servidor MCP HTTP
- **WHEN** o Editor abre com um agente ACP configurado que declara `mcpCapabilities.http=true` (inclusive no Windows com `creationflags=CREATE_NO_WINDOW`)
- **THEN** o processo do agente é iniciado em segundo plano em `QThread` dedicada sem abrir janela de console e sem lançar `TypeError` no transporte, recebe `clientCapabilities` com `fs` e `terminal` desabilitados, e cada nova sessão recebe automaticamente o servidor MCP `editor-aresta` em `http://127.0.0.1:<porta>/mcp`

#### Scenario: Negociação automática para ponte stdio quando o agente não suporta MCP HTTP
- **WHEN** o agente ACP declara `mcpCapabilities.http` ausente ou falso durante `initialize`
- **THEN** o cliente ACP configura `mcpServers` na chamada `session/new` apontando para o próprio executável do Editor com `--mcp-bridge` (ou módulo `editor.mcp.bridge` em ambiente de desenvolvimento) via transporte `stdio`

#### Scenario: Tratamento explícito de autenticação ausente ou expirada
- **WHEN** o agente ACP retorna erro de autenticação ausente ou expirada (ex.: conta Google desconectada)
- **THEN** o sistema sinaliza o estado explícito de autenticação necessária na interface oferecendo ação direta para acionar o fluxo oficial de login do agente (`authenticate` / `--login`), sem mascarar o erro

#### Scenario: Encerramento determinístico sem ciclos de referência nem sinais órfãos
- **WHEN** o painel de agente IA é fechado (`closeEvent`) ou o gerenciador/controlador encerra o subsistema ACP
- **THEN** todas as `QThread`s ativas encerram cooperativamente (incluindo fechamento gracioso do subprocesso `stdin.close` -> `wait` -> `terminate` -> `kill`), todos os sinais cross-thread são desconectados, nenhum ciclo de referência impede a liberação imediata de `ClienteAcp`, `GerenciadorAgenteIa` e painéis associados, e o `GerenciadorAgenteIa` criado pelo controlador é desvinculado de `QApplication`

### Requirement: Painel Lateral de Chat Qt Nativo, Seletor de Modelos, Undo por Turno e Cancelamento Cooperativo
O Editor Aresta MUST oferecer o painel lateral direito `PainelAgenteIa` em widgets Qt nativos com seletor de modo compacto (**`Chat no Editor`** | **`Agente Externo (MCP)`**), streaming, anexos multimodais, seletor de modelo, uso de contexto, "Nova conversa", "Parar", "Desfazer ações deste turno" e botão de configurações `⚙` integralmente legível no cabeçalho.

#### Scenario: Operação 100% funcional sem agente configurado e sem internet
- **WHEN** nenhum agente ACP está configurado ou o computador está sem internet
- **THEN** o painel exibe o estado explícito (convite para conectar ou aviso de offline) com botão de configuração/reconexão, enquanto todas as funcionalidades manuais do Editor permanecem 100% operacionais

#### Scenario: Alternância direta entre Chat no Editor e Agente Externo (MCP) na aba lateral
- **WHEN** o usuário abre o painel lateral de IA (na `TelaDeCarregamento` ou na `JanelaPrincipal`) e seleciona a aba **`Agente Externo (MCP)`** (ou aciona o atalho no menu `⚙`)
- **THEN** o painel exibe diretamente o `WidgetConexaoMcp` compacto (status da porta primária ativa, cópia de URL e grade 2×2 para Antigravity, Codex, Claude Desktop e Cursor) sem sobrepor diálogo modal, permitindo retornar à aba **`Chat no Editor`** preservando a conversa ACP

#### Scenario: Edição livre com botão Desfazer ações deste turno
- **WHEN** o agente executa múltiplas mutações no croqui durante um turno do chat
- **THEN** o usuário permanece livre para navegar e editar na janela, cada mutação do agente entra individualmente no `QUndoStack` (respeitando retenção segura durante salvamento) e a resposta exibe o botão **"Desfazer ações deste turno"**, que reverte as ações do turno até o índice inicial (alertando claramente caso existam edições manuais posteriores intercaladas)

#### Scenario: Cancelamento cooperativo preservando trabalho parcial
- **WHEN** o usuário aciona o botão **"Parar"** no meio de um turno em andamento
- **THEN** o cliente envia `session/cancel` imediatamente, interrompe novas chamadas, preserva as alterações parciais já aplicadas no croqui e exibe botão **"Desfazer alterações parciais"** no chat

### Requirement: Criação de Croqui com IA a partir de PDF na Tela de Abertura com Handoff de Sessão
Quando `--habilitar-acp` estiver ativa, a `TelaDeCarregamento` MUST unificar o acesso de IA em um único botão alternável **`Assistente de IA`** (3 botões legíveis no topo), alternando a aba lateral unificada (`Chat no Editor` | `Agente Externo (MCP)`) conectada ao `ServidorMCP` com restauração de largura ao fechar e handoff contínuo da sessão ACP para a `JanelaPrincipal`.

#### Scenario: Alternância de abertura e fechamento da aba lateral na Tela de Abertura
- **WHEN** a `TelaDeCarregamento` é exibida com `--habilitar-acp` ativa e o usuário clica no botão alternável `Assistente de IA`
- **THEN** apenas 3 botões ficam visíveis no grupo de ações (`Novo croqui`, `Editar croqui oficial`, `Assistente de IA`) com rótulos integralmente legíveis, o primeiro clique abre a aba lateral direita expandindo a janela e marca o botão como ativo, e o segundo clique oculta a aba lateral restaurando a largura anterior da janela sem destruir a sessão ACP em memória

#### Scenario: Continuidade da conversa após criação do croqui pelo agente
- **WHEN** o usuário abre o painel `Assistente de IA` na `TelaDeCarregamento`, anexa um PDF e o agente cria/abre o croqui via `aresta_criar_novo_croqui`
- **THEN** a `JanelaPrincipal` abre para o novo croqui recebendo a mesma sessão ACP ativa e o histórico da conversa no `PainelAgenteIa` sem reiniciar o agente nem perder o contexto

### Requirement: Observabilidade Obrigatória no Sentry com Sanitização de Privacidade
Toda falha operacional relevante do subsistema ACP MUST ser exibida explicitamente na interface e reportada ao Sentry via `editor/core/telemetria.py` com exceção sintetizada sem `f_locals`, prompts, PDFs, caminhos pessoais ou credenciais, preservando no contexto técnico uma `pilha_sanitizada` estruturada contendo apenas arquivo relativo, linha e função.

#### Scenario: Reporte sanitizado de crash do subprocesso ACP
- **WHEN** o processo do agente ACP encerra inesperadamente ou falha no handshake/timeout durante uma sessão ativa
- **THEN** o painel exibe aviso explícito com ação **"Reiniciar agente"** e o evento enviado ao Sentry usa `origem="interna_editor"` com exceção sintetizada sem `f_locals`, contendo apenas metadados técnicos seguros (nome do agente, etapa, código de saída e `pilha_sanitizada` com `arquivo`/`linha`/`funcao` relativos), sem qualquer texto de conversa, caminho pessoal ou token (`ya29.*`, `Bearer`, `sk-*`, `AIza*`, JWT ou GitHub)
