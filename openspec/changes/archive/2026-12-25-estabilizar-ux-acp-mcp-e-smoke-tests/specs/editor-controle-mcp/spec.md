## MODIFIED Requirements

### Requirement: Diálogo de Conexão de Agentes na Interface
O Editor Aresta MUST disponibilizar a configuração de agentes externos MCP via componente reutilizável `WidgetConexaoMcp`: no `DialogoConexaoMcp` clássico quando `--habilitar-acp` estiver desativada, e embutido na aba **`Agente Externo (MCP)`** do painel lateral unificado (`WidgetPainelAgenteIa`, com grade 2×2 para os assistentes) quando `--habilitar-acp` estiver ativa.

#### Scenario: Cópia de configuração de agente em um clique
- **WHEN** o usuário abre o `DialogoConexaoMcp` (com `--habilitar-acp=False`) ou a aba **`Agente Externo (MCP)`** no painel lateral (com `--habilitar-acp=True`) e aciona o botão de Antigravity, Codex, Claude Desktop ou Cursor
- **THEN** o sistema copia para a área de transferência o bloco de configuração formatado com os caminhos e a porta correspondentes ao ambiente em execução

#### Scenario: Acesso ao diálogo MCP externo a partir do painel do Agente na JanelaPrincipal
- **WHEN** o usuário seleciona a aba **`Agente Externo (MCP)`** ou aciona o atalho equivalente no menu de configurações do `PainelAgenteIa` na `JanelaPrincipal`
- **THEN** o Editor garante que o servidor MCP está ativo e exibe o `WidgetConexaoMcp` embutido com a porta da sessão primária ativa e os snippets copiáveis para agentes externos, sem sobrepor diálogo modal

#### Scenario: Priorização da porta primária ativa em múltiplas janelas abertas
- **WHEN** existem múltiplas janelas do Editor Aresta abertas (`27378` como sessão primária em `mcp_sessao.json` e `27379` como janela secundária) e o usuário abre `Conectar Agente de IA (MCP)` a partir da janela secundária ou da `TelaDeCarregamento`
- **THEN** o componente MUST exibir e copiar a URL da porta da sessão primária ativa (`mcp_sessao.json`), recorrendo à porta local apenas quando não existir sessão primária registrada

## ADDED Requirements

### Requirement: Smoke Tests Reais de Integração MCP e ACP na Tela de Abertura e com Croqui Aberto
O repositório MUST manter smoke tests determinísticos e 100% offline cobrindo MCP (HTTP e `--mcp-bridge` stdio) e ACP real (subprocesso Python mínimo via `fabrica_conexao_acp_sdk` de produção) na `TelaDeCarregamento` e na `JanelaPrincipal`, tanto na suíte `pytest` quanto em `smoke_test_pacote.py`.

#### Scenario: Smoke test de subprocesso ACP real e ponte MCP stdio na Tela de Abertura até Croqui Aberto
- **WHEN** a suíte de smoke/integração executa o fluxo ponta a ponta com um agente ACP mínimo real em Python via `stdio` e a ponte `--mcp-bridge`
- **THEN** o cliente ACP conecta via `fabrica_conexao_acp_sdk` real sem `TypeError`, executa ferramentas MCP na `TelaDeCarregamento`, realiza handoff contínuo da sessão ao abrir/importar o croqui na `JanelaPrincipal`, executa leitura/edição MCP no croqui aberto com Undo por turno, bloqueia ferramentas proibidas (`run_command`) na jaula fail-closed e encerra com código 0

#### Scenario: Smoke test pós-build do pacote empacotado cobrindo MCP stdio e modo --habilitar-acp
- **WHEN** `smoke_test_pacote.py` valida o binário empacotado (Windows, macOS ou Linux Flatpak)
- **THEN** a passagem padrão (sem `--habilitar-acp`) valida MCP HTTP e a ponte `--mcp-bridge` do executável empacotado tanto na `TelaDeCarregamento` quanto na `JanelaPrincipal`, e a verificação com `--habilitar-acp` valida a conexão ACP real do binário empacotado contra o agente ACP mínimo via `--acp-smoke-agent` atravessando a abertura de croqui com handoff até a `JanelaPrincipal`
