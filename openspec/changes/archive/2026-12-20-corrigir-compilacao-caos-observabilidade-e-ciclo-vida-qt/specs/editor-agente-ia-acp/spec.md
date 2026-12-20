## MODIFIED Requirements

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
