# Tasks

## 1. Correção do Transporte ACP (Issue #159) e Telemetria Sanitizada

- [x] 1.1 Em TDD, criar `editor/ia/agente_acp_smoke.py` (servidor ACP mínimo real sobre `stdio` via `acp.run_agent` sem dependência de PySide6, suportando `initialize`, `new_session`, `prompt` com comandos determinísticos, `request_permission` e chamadas MCP HTTP e `stdio` `--mcp-bridge`) e seu teste espelhado `editor/ia/agente_acp_smoke_test.py` com 100% de cobertura comportamental.
- [x] 1.2 Em TDD, corrigir `fabrica_conexao_acp_sdk` em `editor/ia/cliente_acp.py` para lançar subprocessos via `asyncio.create_subprocess_exec` (suportando `creationflags=CREATE_NO_WINDOW` no Windows, `env`, `cwd`, `limit`) + `acp.connect_to_agent` + encerramento gracioso, removendo `# pragma: no cover` e verificando via `editor/ia/cliente_acp_test.py` contra o subprocesso real `agente_acp_smoke` com 100% de cobertura de linhas e branches.
- [x] 1.3 Em TDD, enriquecer `reportar_erro_acp` em `editor/core/telemetria.py` para anexar `pilha_sanitizada` (`arquivo_relativo:linha em funcao`, sem jamais acessar `f_locals`, prompts, caminhos pessoais ou tokens), verificando em `editor/core/telemetria_test.py` com 100% de cobertura nos trechos alterados.

## 2. UX Unificada de Assistente de IA (`--habilitar-acp`) e Correção de Layout

- [x] 2.1 Em TDD, extrair `WidgetConexaoMcp` reutilizável em `editor/views/dialogos/dialogo_conexao_mcp.py` (com grade 2×2 dos 4 assistentes cabendo em `340–360px` e `atualizar_status_porta`), refatorando `DialogoConexaoMcp` para reutilizá-lo sem regressão de API pública, validado em `editor/views/dialogos/dialogo_conexao_mcp_test.py` (100% cobertura).
- [x] 2.2 Em TDD, adicionar no `WidgetPainelAgenteIa` (`editor/views/painel_agente_ia.py`) a barra compacta de 2 modos (**`Chat no Editor`** | **`Agente Externo (MCP)`** embutindo `WidgetConexaoMcp`), corrigir o botão `⚙` no cabeçalho (sem seta escondendo o ícone) e validar em `editor/views/painel_agente_ia_test.py` com 100% de cobertura de linhas e branches.
- [x] 2.3 Em TDD, unificar a `TelaDeCarregamento` (`editor/legacy_views/tela_de_carregamento.py`) sob `--habilitar-acp=True` para exibir 3 botões legíveis (`Novo croqui`, `Editar croqui oficial`, `Assistente de IA` checkable com ícone `"ia"` atuando como toggle abre/fecha restaurando a largura anterior da janela) mantendo `--habilitar-acp=False` idêntico à produção (`Conectar Agente de IA (MCP)...` abrindo `DialogoConexaoMcp`), validado em `editor/legacy_views/tela_de_carregamento_test.py` e `editor/legacy_views/area_principal_test.py` + atualizar `editor/ia/README.md`.

## 3. Smoke Tests Ponta a Ponta de MCP e ACP (Pytest e Pós-Build)

- [x] 3.1 Criar suíte de integração ponta a ponta `editor/ia/smoke_integracao_acp_mcp_test.py` exercitando o caminho real de produção (`ControladorAplicativo`, `ServidorMCP`, `preparar_comando_subprocesso`, `fabrica_conexao_acp_sdk`, agente ACP real em subprocesso e ponte `--mcp-bridge` real) na `TelaDeCarregamento` (sem croqui), no handoff contínuo e na `JanelaPrincipal` (com croqui aberto, edição MCP + Undo por turno + bloqueio fail-closed de `run_command`).
- [x] 3.2 Adicionar suporte à sub-flag CLI `--acp-smoke-agent` e à condução opcional de smoke test ACP (`--smoke-test --habilitar-acp`) em `editor/main.py` (sem PySide6 no modo `--acp-smoke-agent`), validando em `editor/main_test.py`.
- [x] 3.3 Estender `editor/release_tools/smoke_test_pacote.py` (preservando ausência total de `PySide6`) e `editor/release_tools/smoke_test_pacote_test.py` para validar: (a) na passagem padrão, a ponte `--mcp-bridge` real do executável empacotado tanto na `TelaDeCarregamento` quanto na `JanelaPrincipal`; (b) passagem dedicada `--smoke-test --habilitar-acp` conectando o executável empacotado ao próprio `--acp-smoke-agent` atravessando `TelaDeCarregamento` -> handoff -> `JanelaPrincipal`.

## 4. Verificação Final e Qualidade

- [x] 4.1 Executar `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .`, cobertura 100% (linhas e branches) nos módulos novos/modificados e suíte completa `pytest`, confirmando 100% de aprovação sem regressões (incluindo testes de arquitetura/Robô Caótico).

## Workflow follow-up

- Sincronizar os deltas OpenSpec em `openspec/specs/` e arquivar a mudança `estabilizar-ux-acp-mcp-e-smoke-tests` (`/openspec-archive-change`).
- Commitar com DCO (`-s`), enviar branch, abrir Pull Request referenciando `Fixes #159`, aguardar CI 100% verde e acionar merge via `/aprovar`.
