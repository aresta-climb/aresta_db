# Spec Delta

## MODIFIED Requirements

### Requirement: Diálogo de Conexão de Agentes na Interface
O Editor Aresta MUST manter o diálogo `Conectar Agente de IA (MCP)` funcional, acessível no menu de configurações do painel `PainelAgenteIa` na `JanelaPrincipal` e diretamente na `TelaDeCarregamento`.

#### Scenario: Cópia de configuração de agente em um clique
- **WHEN** o usuário abre o diálogo `Conectar Agente de IA (MCP)` e aciona o botão de copiar configuração para Antigravity, Codex, Claude Desktop ou Cursor
- **THEN** o sistema copia para a área de transferência o bloco de configuração formatado com os caminhos e a porta correspondentes ao ambiente em execução

#### Scenario: Acesso ao diálogo MCP externo a partir do painel do Agente na JanelaPrincipal
- **WHEN** o usuário abre o menu de configurações/conexão externa dentro do `PainelAgenteIa` na `JanelaPrincipal`
- **THEN** o Editor garante que o servidor MCP está ativo e exibe o `DialogoConexaoMcp` com a porta da sessão primária ativa e os snippets copiáveis para agentes externos

#### Scenario: Priorização da porta primária ativa em múltiplas janelas abertas
- **WHEN** existem múltiplas janelas do Editor Aresta abertas (`27378` como sessão primária em `mcp_sessao.json` e `27379` como janela secundária) e o usuário abre `Conectar Agente de IA (MCP)` a partir da janela secundária ou da `TelaDeCarregamento`
- **THEN** o diálogo MUST exibir e copiar a URL da porta da sessão primária ativa (`mcp_sessao.json`), recorrendo à porta local apenas quando não existir sessão primária registrada

## ADDED Requirements

### Requirement: Modo Ponte stdio Embutido no Executável (`--mcp-bridge`)
O ponto de entrada principal do Editor (`editor/main.py`) MUST tratar a flag `--mcp-bridge` antes de qualquer importação de `PySide6` ou configuração de ambiente gráfico, reconfigurando `stdin`, `stdout` e `stderr` em UTF-8 e executando `executar_ponte_stdio` com timeout compatível com ferramentas longas (`>= 180 s`) e respeito a `ARESTA_MCP_PORTA`.

#### Scenario: Execução do executável com --mcp-bridge sem inicializar GUI
- **WHEN** o Editor é invocado com o argumento `--mcp-bridge` recebendo JSON-RPC 2.0 com caracteres acentuados UTF-8 em `stdin`
- **THEN** o processo encaminha mensagens linha a linha entre `stdin`/`stdout` e a instância do `ServidorMCP` alvo (respeitando `ARESTA_MCP_PORTA` em multi-janela) sem importar `PySide6.QtWidgets` e encerra com código `0` ao final da entrada

### Requirement: Empacotamento e Resolução Congelada das Skills de Domínio de Croqui
Os pipelines de empacotamento do Editor (Windows, macOS, tarball de código-fonte e Linux Flatpak) MUST empacotar estritamente as 7 skills de domínio de croqui e `aresta_api/proto/croqui.proto` (excluindo arquivos `*_test.py` e `*_fake.py` em produção), e o servidor MCP MUST resolver ambos os caminhos em desenvolvimento, PyInstaller (`sys._MEIPASS`) e Flatpak.

#### Scenario: Leitura de skills e esquema Protobuf via MCP em build empacotado
- **WHEN** `aresta_listar_skills`, `aresta_ler_skill` e `aresta_obter_esquema_proto` são chamados em ambiente empacotado sob `sys._MEIPASS` ou `/app/share/aresta-editor`
- **THEN** as ferramentas localizam as 7 skills de domínio de croqui e `croqui.proto` sem depender de clone do repositório Git e sem incluir bibliotecas `*_fake.py` no pacote final
