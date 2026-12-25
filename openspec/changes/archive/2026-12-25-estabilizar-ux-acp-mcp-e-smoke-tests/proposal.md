# Proposal

## Why

Ao testar o assistente de IA embutido (PEA-0027) em uma máquina Windows real com o Google Antigravity (`agy acp`), foram identificados três problemas interligados:
1. **Falha imediata no handshake ACP no Windows ([Issue #159](https://github.com/aresta-climb/aresta_db/issues/159) / Sentry `ARESTA-EDITOR-1M`)**: `fabrica_conexao_acp_sdk` repassa `creationflags=CREATE_NO_WINDOW` para `acp.spawn_agent_process`, cujo `spawn_stdio_transport` não aceita esse parâmetro, disparando `TypeError` — além de `reportar_erro_acp` omitir a localização sanitizada do stack trace no Sentry.
2. **Ergonomia quebrada na Tela de Abertura com `--habilitar-acp`**: os quatro botões lado a lado (`Novo croqui`, `Editar croqui oficial`, `✨ Criar croqui com IA / a partir de PDF` e `Conectar Agente de IA (MCP)...`) excedem a largura da janela e truncam os rótulos, há duplicidade de entrada entre ACP e MCP, o botão de IA não funciona como alternador (toggle) para fechar a aba lateral, e o botão `⚙` do painel lateral tem o ícone escondido pela seta do menu.
3. **Lacuna nos smoke tests**: os testes unitários usam fake em memória e o smoke test pós-build apenas executava `import acp`, sem exercitar `fabrica_conexao_acp_sdk` com subprocesso ACP real nem a ponte `--mcp-bridge` na `TelaDeCarregamento` e na `JanelaPrincipal`.

*Governança PEA*: trata-se de correção de bug (Issue #159), refinamento de UX dentro da flag experimental `--habilitar-acp` da **PEA-0027** (já aprovada e integrada na `main`) e ampliação de testes técnicos de smoke/integração, dispensando abertura de nova PEA conforme Princípio XI do `AGENTS.md`.

## What Changes

- **Correção do transporte ACP e telemetria sanitizada com localização (Issue #159)**:
  - Substituir a delegação a `acp.spawn_agent_process` em `fabrica_conexao_acp_sdk` pelo lançamento direto via `asyncio.create_subprocess_exec` (suportando `creationflags=CREATE_NO_WINDOW` no Windows) acoplado a `acp.connect_to_agent` e encerramento gracioso (`stdin.close` -> `wait` -> `terminate` -> `kill`), removendo `# pragma: no cover`.
  - Enriquecer `reportar_erro_acp` com `pilha_sanitizada` contendo apenas `arquivo_relativo`, `linha` e `funcao` (extraídos via `traceback.extract_tb`, sem jamais ler `f_locals`, prompts, PDFs, caminhos pessoais ou credenciais).
- **UX unificada de Assistente de IA (`--habilitar-acp`) mantendo produção inalterada (`--habilitar-acp=False`)**:
  - Extrair `WidgetConexaoMcp` reutilizável (com grade 2×2 dos 4 assistentes cabendo em `340–360px`), usado internamente tanto pelo `DialogoConexaoMcp` clássico (quando `--habilitar-acp` está desligada) quanto na nova aba interna **`Agente Externo (MCP)`** do `WidgetPainelAgenteIa`.
  - Adicionar seletor de modo compacto no topo do `WidgetPainelAgenteIa` (**`Chat no Editor`** | **`Agente Externo (MCP)`**) e corrigir a exibição do botão `⚙` no cabeçalho.
  - Na `TelaDeCarregamento` com `--habilitar-acp=True`, unificar em **3 botões legíveis** (`Novo croqui`, `Editar croqui oficial`, `Assistente de IA` com ícone `"ia"` e comportamento *toggle* que abre/expande a aba lateral e fecha restaurando a largura anterior da janela, preservando a sessão ACP em memória). Com `--habilitar-acp=False`, manter intacto o fluxo de produção (`Conectar Agente de IA (MCP)...` abrindo `DialogoConexaoMcp`).
- **Smoke tests reais de MCP e ACP (Tela de Abertura e Croqui Aberto)**:
  - Criar biblioteca `test-only` de agente ACP mínimo real em Python (`editor/ia/agente_acp_smoke_fake.py` + `editor/ia/agente_acp_smoke_fake_test.py`) que fala protocolo ACP JSON-RPC 2.0 real sobre `stdio` e chama ferramentas no `ServidorMCP` local real.
  - Adicionar suíte de smoke/integração no `pytest` cobrindo subprocesso ACP real (`preparar_comando_subprocesso` + `fabrica_conexao_acp_sdk` de produção), ponte `--mcp-bridge` real e HTTP MCP tanto na `TelaDeCarregamento` quanto na `JanelaPrincipal` (incluindo handoff contínuo e bloqueio fail-closed de `run_command`).
  - Estender `editor/release_tools/smoke_test_pacote.py` (e o condutor `--smoke-test` em `editor/main.py`) para validar `--mcp-bridge` real do executável empacotado nos dois estados e executar uma verificação dedicada com `--smoke-test --habilitar-acp` conectando o pacote real ao agente ACP mínimo via `stdio` (da `TelaDeCarregamento` até a `JanelaPrincipal`).

## Capabilities

### New Capabilities
*(Nenhuma nova capacidade de produto; evolução e estabilização das capacidades existentes.)*

### Modified Capabilities
- `editor-agente-ia-acp`: corrigir o lançamento de subprocesso ACP no Windows (`create_subprocess_exec` + `connect_to_agent`), enriquecer o reporte Sentry sanitizado com pilha estruturada sem `f_locals`, unificar o painel lateral com abas `Chat no Editor` | `Agente Externo (MCP)` e tornar o botão `Assistente de IA` da `TelaDeCarregamento` um *toggle* único com 3 botões legíveis sob `--habilitar-acp`.
- `editor-controle-mcp`: disponibilizar o `WidgetConexaoMcp` reutilizável embutido na aba `Agente Externo (MCP)` do painel lateral quando `--habilitar-acp` está ativo (mantendo `DialogoConexaoMcp` intacto quando `--habilitar-acp=False`) e garantir cobertura de smoke test real da ponte `--mcp-bridge` na `TelaDeCarregamento` e na `JanelaPrincipal`.
- `editor-area-principal`: refletir a unificação da aba `Agente Externo (MCP)` dentro do `PainelAgenteIa` e do botão toggle único na `TelaDeCarregamento` quando `--habilitar-acp=True`, preservando o comportamento de produção quando `--habilitar-acp=False`.

## Impact

- `editor/ia/cliente_acp.py`, `editor/ia/cliente_acp_test.py`
- `editor/core/telemetria.py`, `editor/core/telemetria_test.py`
- `editor/views/dialogos/dialogo_conexao_mcp.py`, `editor/views/dialogos/dialogo_conexao_mcp_test.py`
- `editor/views/painel_agente_ia.py`, `editor/views/painel_agente_ia_test.py`
- `editor/legacy_views/tela_de_carregamento.py`, `editor/legacy_views/tela_de_carregamento_test.py`
- `editor/ia/agente_acp_smoke_fake.py`, `editor/ia/agente_acp_smoke_fake_test.py`, `editor/ia/smoke_integracao_acp_mcp_test.py`
- `editor/main.py`, `editor/main_test.py`
- `editor/release_tools/smoke_test_pacote.py`, `editor/release_tools/smoke_test_pacote_test.py`
