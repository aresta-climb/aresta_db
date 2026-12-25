# Design

## Context

Veja [proposal.md](proposal.md) para motivação e escopo completo (Issue #159 / Sentry `ARESTA-EDITOR-1M`, UX unificada sob `--habilitar-acp` e smoke tests reais de MCP/ACP).

Restrições críticas do repositório:
- `editor/release_tools/smoke_test_pacote.py` **não** pode importar `PySide6` no processo orquestrador (executado em hosts Linux CI sem `libEGL.so.1` fora do Flatpak).
- `FlagsExperimentais.acp` é `False` por padrão em produção; todos os fluxos de produção sem `--habilitar-acp` devem permanecer intactos.
- Princípios do `AGENTS.md`: 100% PT-BR, Library-First, TDD estrito com espelhamento 1:1, 100% cobertura de linhas e branches nos módulos novos/modificados, zero mocks de código interno e `< 8 ms` na thread principal Qt.

## Goals / Non-Goals

**Goals:**
- Corrigir definitivamente a Issue #159 removendo o uso de `acp.spawn_agent_process` (incompatível com `creationflags`) em favor de `asyncio.create_subprocess_exec` + `acp.connect_to_agent`, com testes reais sobre subprocesso.
- Enriquecer `reportar_erro_acp` com `pilha_sanitizada` (`arquivo`, `linha`, `funcao` sem `f_locals`) para diagnóstico imediato no Sentry mantendo privacidade absoluta.
- Unificar a entrada de IA sob `--habilitar-acp` tanto na `TelaDeCarregamento` (3 botões legíveis + toggle abre/fecha restaurando largura) quanto no painel lateral (`Chat no Editor` | `Agente Externo (MCP)` embutindo `WidgetConexaoMcp`).
- Cobrir MCP (HTTP + `--mcp-bridge` stdio) e ACP real (subprocesso Python mínimo via `stdio`) nos dois estados (`TelaDeCarregamento` e `JanelaPrincipal`) tanto no `pytest` quanto no `smoke_test_pacote.py`.

**Non-Goals:**
- Habilitar `--habilitar-acp` por padrão em releases estáveis (continua experimental atrás da flag).
- Testar contra o binário proprietário `agy` no CI remoto (os smoke tests devem ser 100% offline e determinísticos via agente ACP mínimo real em Python).
- Alterar o contrato de ferramentas MCP ou o protocolo ACP.

## Decisions

### 1. Lançamento direto do subprocesso ACP em `fabrica_conexao_acp_sdk`
- **Decisão**: Em [cliente_acp.py](../../../editor/ia/cliente_acp.py), implementar `fabrica_conexao_acp_sdk` usando diretamente `asyncio.create_subprocess_exec(comando, *args, stdin=PIPE, stdout=PIPE, stderr=PIPE, **kwargs_subproc)` + `acp.connect_to_agent(cliente, proc.stdin, proc.stdout)`, aceitando `creationflags` no Windows (além de `env`, `cwd`, `limit`), com encerramento cooperativo (`conn.close()` -> `stdin.close()` -> `wait_for(proc.wait)` -> `terminate()` -> `kill()`).
- **Alternativas consideradas**: Remover `CREATE_NO_WINDOW` para continuar chamando `acp.spawn_agent_process` (rejeitada: abriria janela preta de terminal no Windows a cada abertura do editor, violando UX desktop e PEA-0027).
- **Testabilidade**: Remover `# pragma: no cover` de `fabrica_conexao_acp_sdk` e exercitá-la diretamente com o agente ACP mínimo real em Python.

### 2. Pilha sanitizada estruturada em `reportar_erro_acp`
- **Decisão**: Em [telemetria.py](../../../editor/core/telemetria.py), quando `erro` for `BaseException` com `__traceback__`, extrair até os 12 últimos frames com `traceback.extract_tb(erro.__traceback__)`, normalizando cada caminho para um rótulo seguro (a partir de `editor/`, `scripts/`, `coleta_de_betas/`, `serving/`, `site-packages/` ou apenas `basename` caso fora do repo — nunca contendo `C:\Users\<nome>` ou `/home/<nome>`), e incluir `pilha_sanitizada: list[str]` (ex.: `"editor/ia/cliente_acp.py:171 em fabrica_conexao_acp_sdk"`) em `ctx_seguro`, mantendo `ErroAcpSanitizado` sem `__traceback__` original para garantir zero captura de `f_locals`.
- **Alternativas consideradas**: Passar a exceção original ao Sentry com `include_local_variables=False` global (rejeitada: removeria `f_locals` de crashes comuns de UI/Protobuf do editor inteiro, reduzindo diagnosticabilidade de bugs não-ACP).

### 3. Extração de `WidgetConexaoMcp` e painel lateral unificado com 2 abas
- **Decisão**:
  - Em `editor/views/dialogos/dialogo_conexao_mcp.py`, extrair `WidgetConexaoMcp(QWidget)` contendo o status da porta primária, linha de URL + copiar, grade `QGridLayout` 2×2 dos 4 assistentes (`Google Antigravity`, `OpenAI Codex`, `Claude Desktop`, `Cursor`), instrução, `QPlainTextEdit` de snippet e botão copiar + feedback, além de um método público `atualizar_status_porta(porta, servidor_ativo)`.
  - `DialogoConexaoMcp(QDialog)` passa a encapsular `WidgetConexaoMcp` + botão `Fechar`, preservando 100% dos atributos e métodos públicos existentes (`porta`, `servidor_ativo`, `url_http`, `edit_url`, `btn_antigravity`, `gerar_snippet_*`, etc.) para compatibilidade total com prod e testes existentes.
  - Em `WidgetPainelAgenteIa` (`editor/views/painel_agente_ia.py`), introduzir uma pilha externa `self.paginas_modo` controlada por dois botões segmentados compactos no topo (**`Chat no Editor`** e **`Agente Externo (MCP)`**):
    - Modo 0 (`Chat no Editor`): cabeçalho do agente + contexto + banner + `self.paginas` (0 = desconectado, 1 = chat).
    - Modo 1 (`Agente Externo (MCP)`): `self.widget_conexao_mcp = WidgetConexaoMcp(...)` atualizado com a porta MCP ativa (respeitando `obter_porta_primaria_ativa` quando disponível ou `self.porta_mcp`).
    - No menu `⚙` (corrigido com `QPushButton::menu-indicator { image: none; }` e largura adequada para exibir `⚙` nitidamente), a ação `Conectar Agente Externo (MCP)...` alterna para a aba `Agente Externo (MCP)` (e aciona o callback opcional `ao_solicitar_conexao_mcp` se explicitamente injetado para garantir que o servidor MCP esteja ativo, sem abrir modal redundante quando a aba embutida é usada — ou mantendo o callback para testes que o injetam!).
      - *Detalhe de contrato*: quando `WidgetPainelAgenteIa` recebe `ao_solicitar_conexao_mcp` (como em testes unitários existentes que validam o callback ou para garantir partida da rede MCP), ao selecionar a aba `Agente Externo (MCP)` ou clicar no atalho, chamamos `ao_garantir_mcp_ativo` (ou `ao_solicitar_conexao_mcp` quando fornecido apenas como gancho de ativação, sem abrir `DialogoConexaoMcp` modal na `JanelaPrincipal`/`TelaDeCarregamento` quando `--habilitar-acp=True`!).
  - Na `TelaDeCarregamento`:
    - Quando `flags_experimentais.acp=True`: `btn_mcp` fica oculto (`setVisible(False)`), e `btn_criar_com_ia` exibe o texto legível **`Assistente de IA`** com ícone `Icones.obter("ia")`, `setCheckable(True)`, funcionando como **toggle**:
      - Ao abrir: salva `self._largura_antes_painel_ia = self.width()`, garante o `ServidorMCP`, cria/mostra `container_agente_ia`, expande para `max(self.width(), 1120)` e marca o botão como ativo.
      - Ao clicar novamente: oculta `container_agente_ia`, restaura `self.resize(self._largura_antes_painel_ia, self.height())` e desmarca o botão, mantendo a sessão ACP em memória pronta para reabertura.
    - Quando `flags_experimentais.acp=False`: comportamento 100% idêntico à produção atual (`btn_criar_com_ia` oculto, `btn_mcp` visível abrindo `DialogoConexaoMcp`).
    - Em `#grupo_acoes QPushButton`: ajustar `min-width` e `padding` para que os 3 botões nunca cortem texto mesmo em `650px`.

### 4. Agente ACP mínimo real em Python e Smoke Tests em 2 camadas
- **Decisão**:
  - Criar `editor/ia/agente_acp_smoke.py` (módulo `test-only` sem PySide6, executável via `python -m editor.ia.agente_acp_smoke` ou caminho direto do script): implementa um servidor ACP real sobre `stdin/stdout` usando `acp.run_agent` (do SDK oficial `agent-client-protocol`)!
  - Comportamento determinístico configurável por prompts ou variáveis de ambiente:
    - Responde `initialize` anunciando `mcp_capabilities.http=True` (ou `False` para testar `--mcp-bridge` stdio via env `ARESTA_ACP_SMOKE_FORCAR_STDIO=1`), `prompt_capabilities.image=True`, `field_meta={"antigravity": {"systemPrompt": {"append": True}}}` e 2 modelos selecionáveis.
    - Responde `new_session` armazenando `cwd` e `mcp_servers` recebidos.
    - No `prompt`, interpreta comandos determinísticos simples no texto (ex.: `SMOKE:LISTAR_CROQUIS`, `SMOKE:IMPORTAR:<id>`, `SMOKE:EDITAR_NOME:<novo_nome>`, `SMOKE:TESTAR_BLOQUEIO_TERMINAL`):
      - Pede permissão via `conn.request_permission(...)` para `call_mcp_tool` (`editor-aresta`) ou `run_command` (para validar a jaula fail-closed);
      - Quando aprovado, chama a ferramenta real no `ServidorMCP` recebido em `mcp_servers` (via HTTP `httpx` ou lançando o subprocesso `McpServerStdio` `--mcp-bridge` real!) e devolve o resultado em chunks `AgentMessageChunk`.
  - **Camada 1 (`pytest`)**: `editor/ia/smoke_integracao_acp_mcp_test.py` exercita com `ControladorAplicativo` + `ServidorMCP` real + `fabrica_conexao_acp_sdk` real + `--mcp-bridge` real os cenários: (a) `TelaDeCarregamento` (MCP HTTP, `--mcp-bridge` e ACP real), (b) transição/handoff contínuo da sessão ACP para `JanelaPrincipal`, (c) `JanelaPrincipal` com croqui aberto (MCP HTTP, `--mcp-bridge`, edição via ACP com Undo por turno e bloqueio de `run_command`).
  - **Camada 2 (`smoke_test_pacote.py` + `editor/main.py`)**:
    - Na passagem padrão (sem `--habilitar-acp`), além do MCP HTTP já validado, exercita o próprio comando empacotado com `--mcp-bridge` (em subprocesso real `stdin/stdout`) fazendo chamada JSON-RPC real tanto na `TelaDeCarregamento` (`aresta_listar_croquis`) quanto na `JanelaPrincipal` (`aresta_obter_arvore`).
    - Adiciona a passagem ACP pós-build (`executar_smoke_test_acp_pacote`, acionada automaticamente ao final de `executar_smoke_test_pacote` ou configurável por flag `--pular-acp` apenas se necessário em cenários de teste unitário): sobe o pacote empacotado com `--smoke-test --habilitar-acp`, pré-configura `preferencias_ia.json` no diretório temporário isolado com `agente_comando_customizado = sys.executable` e `agente_args_customizados = [str(caminho_agente_acp_smoke)]`, e o condutor `--smoke-test` em `editor/main.py` (quando `flags_experimentais.acp` está ativa e o arquivo marcador `.smoke_acp_prompts.json` existe) conduz a sessão ACP real na `TelaDeCarregamento` -> abertura/handoff para `JanelaPrincipal` -> chamada MCP + bloqueio de terminal com croqui aberto -> grava `.smoke_test_acp_concluido.json` e fecha limpo com código 0!
    - **Importante para Flatpak**: no sandbox Flatpak, o `sys.executable` do host não é visível dentro do sandbox — nesse caso, o próprio executável empacotado suporta uma sub-flag ou comando interno `--acp-smoke-agent` (ou script montado no diretório `--filesystem` com `python3` interno do runtime Flatpak) — **melhor ainda**: se `editor/main.py` reconhecer `--acp-smoke-agent` (similar a `--mcp-bridge`, rodando apenas quando explicitamente invocado e sem abrir Qt!), o binário empacotado do Windows (`EditorAresta.exe`), macOS (`EditorAresta`) **E** Linux Flatpak (`flatpak run ...`) pode lançar **a si mesmo** com `--acp-smoke-agent` sem depender de `python` externo no host nem no sandbox Flatpak!!

## Matriz de Integração Transversal

| Fluxo / Dimensão do Ecossistema | Impacto desta Mudança e Garantia de Integração |
| :--- | :--- |
| **Criação do zero (`Novo croqui`)** | Mantém o botão `Novo croqui` integralmente legível na `TelaDeCarregamento` (3 botões no total) e valida criação/abertura via ACP+MCP no smoke test. |
| **Carregamento de croqui** | `TelaDeCarregamento` fecha/oculta a aba lateral sem interferir no `WorkerAberturaCroqui`; quando um croqui é aberto via MCP durante sessão ACP ativa, o handoff preserva sessão e histórico para `JanelaPrincipal`. |
| **Edição (Árvore, Formulários, Mapas, Imagens, Betas)** | Edições disparadas pelo agente ACP continuam passando 100% pelo `ServidorMCP` -> `DespachanteQt` -> `CroquiController` -> `QUndoStack`, testadas agora com subprocesso ACP real. |
| **Exclusão e renomeação** | Sem impacto em exclusão/renomeação de croquis ou entidades; `WidgetConexaoMcp` lê a porta ativa sem reter referências a arquivos de croqui. |
| **Persistência em background (`salvamento_assincrono`)** | Preservada integralmente; o `DespachanteQt` mantém a barreira de salvamento para chamadas vindas tanto do MCP HTTP quanto do ACP real / `--mcp-bridge`. |
| **Recompilação experimental (`aresta_salvar` / `aresta_compilar`)** | Validada no smoke test pós-build com traduções, PDF e salvamento completo após mutações MCP/ACP. |
| **Descarte de alterações** | Sem impacto; o toggle da aba lateral na `TelaDeCarregamento` não dispara ações destrutivas e preserva o histórico de croquis. |
| **Recuperação de diário (`diario_pendente.bin`)** | Preservada; edições via agente ACP real entram no `QUndoStack` e no diário transacional normalmente. |
| **Teardown / encerramento limpo** | `fabrica_conexao_acp_sdk` implementa fechamento cooperativo ordenado (`conn.close` -> `stdin.close` -> `wait` -> `terminate` -> `kill`); `TelaDeCarregamento.closeEvent`/`accept`/`reject` encerram a `QThread` ACP quando não há handoff; zero `QThread` ou subprocesso zumbi. |
| **UX e atalhos globais** | Botão `Assistente de IA` na `TelaDeCarregamento` espelha o botão toggle `Agente IA` da `JanelaPrincipal`; `WidgetConexaoMcp` funciona em largura `340px` (grade 2×2) e mantém `DialogoConexaoMcp` inalterado quando `--habilitar-acp=False`. |
| **Robô Caótico** | Inalterado (roda com `FlagsExperimentais()` padrão, `acp=False`, sem instanciar painel ACP). |
| **Smoke Test pós-build (`smoke_test_pacote.py`)** | Estendido diretamente: além do fluxo padrão (agora com `--mcp-bridge` real nos dois estados), executa passagem dedicada `--smoke-test --habilitar-acp` com agente ACP real via `--acp-smoke-agent`, compatível com Windows PyInstaller/MSIX, macOS `.app` (ARM64/Intel) e Linux Flatpak, mantendo `smoke_test_pacote.py` 100% livre de `PySide6`. |

## Risks / Trade-offs

- **Risco: `--acp-smoke-agent` exposto no binário final** → **Mitigação**: o flag só roda um servidor stdio determinístico inofensivo (sem acesso a rede externa, shell ou escrita em disco) e exige invocação explícita de CLI, idêntico ao `--smoke-test` e `--mcp-bridge` já presentes em `editor/main.py`.
- **Risco: Flakiness de subprocessos reais em CI Linux/Windows/macOS** → **Mitigação**: timeouts generosos mas determinísticos (`15s` handshake/prompt), encerramento garantido em `finally` (`terminate` + `kill`), buffer de stream adequado (`limit=4 * 1024 * 1024`) e execução 100% em loopback local sem dependência de rede externa.
- **Risco: Quebra de testes existentes de `PainelAgenteIa` ou `TelaDeCarregamento`** → **Mitigação**: manter nomes públicos estáveis (`btn_criar_com_ia`, `painel_agente_ia`, `ao_clicar_criar_com_ia`, `DialogoConexaoMcp`, `btn_mcp_externo` / aba MCP) e atualizar/adicionar testes comportamentais mantendo 100% de cobertura de linhas e branches.
