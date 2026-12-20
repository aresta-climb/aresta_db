# Design

## Context

Conforme estabelecido na **PEA-0027** (e seu Anexo Técnico em `aresta_api/peas/anexos/PEA-0027-anexo-tecnico.md`), o Editor Aresta já dispõe de um servidor local MCP completo (`editor/mcp/servidor.py` + `registro_ferramentas.py`), despacho thread-safe para a thread principal Qt (`DespachanteQt`), histórico de Undo/Redo (`GerenciadorHistorico` / `QUndoStack`) e retenção segura durante salvamento (`GerenciadorTarefasBackground`).

Esta mudança introduz a camada nativa de comunicação com agentes externos via protocolo aberto **ACP** (*Agent Client Protocol*), acoplando-a ao `ServidorMCP` local já existente, mantendo o editor 100% funcional offline/sem IA e preservando o orçamento de `< 8 ms` na thread principal Qt e o sandbox fechado no Linux Flatpak.

## Goals / Non-Goals

**Goals:**
- Integrar o SDK oficial `agent-client-protocol` (`>=1.1.0`) rodando em thread dedicada com event loop `asyncio` próprio.
- Consumir o **ACP Registry oficial** (`registry.json`) com cache local, detecção automática multiplataforma de CLIs já instalados e download verificado por SHA-256 (com extração anti-*path traversal*) para agentes `binary`.
- Aplicar contenção *fail-closed* rigorosa (`PoliticaPermissoesAcp` + `cwd` isolado de anexos + `clientCapabilities` sem `fs`/`terminal` + modo `default`).
- Expor `--mcp-bridge` no executável principal e empacotar as 7 skills de domínio nos builds Windows, macOS e Linux.
- Integrar painel lateral Qt nativo (`PainelAgenteIa`), fluxo de PDF na `TelaDeCarregamento` com *handoff* de sessão, botão na aba Betas e geração sob demanda no `PublishDialog`.
- Garantir 100% de cobertura comportamental em TDD com Fakes determinísticos (`RegistroAcpFake`, `ServidorAcpFake`), sem `unittest.mock`/`patch` para código interno.

**Non-Goals:**
- BYOK (chaves de API REST diretas para OpenAI, Anthropic, Gemini ou Ollama) e qualquer servidor/proxy de IA custeado pelo Aresta.
- Histórico persistente de conversas antigas (`session/list`/`session/load` — reservado para v2).
- `flatpak-spawn --host` ou `--talk-name=org.freedesktop.Flatpak` no manifesto Flatpak.
- Dependência de `QtWebEngine` (toda a UI permanece em `pyside6-essentials`).

## Decisions

### 1. Arquitetura Library-First em `editor/ia/`

Separamos o subsistema em módulos coesos, independentes da UI e 100% testáveis isoladamente:
- **`editor/ia/preferencias_ia.py`**: persistência JSON atômica das preferências de IA em `<dir_dados_editor>/preferencias_ia.json` (`painel_agente_visivel` com padrão `True`, `agente_selecionado_id`, `agente_comando_customizado`, `modelo_preferido`). Evita espalhar leitura/escrita de configuração em widgets Qt.
- **`editor/ia/catalogo_acp.py`**: consome `registry.json` via `ClienteHttpRegistroProtocolo` (injetável para `RegistroAcpFake`), detecta executáveis locais em `PATH` e caminhos padrão por SO (`%LOCALAPPDATA%\agy\bin\agy.exe`, `%USERPROFILE%\.local\bin`, `%APPDATA%\npm`, `~/.local/bin`, `/opt/homebrew/bin`, `/usr/local/bin`), detecta ambiente Flatpak (`/.flatpak-info` — operando estritamente na pasta gravável interna) e executa download + verificação SHA-256 + extração segura:
  - Extração de `.tar.gz` com `tarfile.extractall(..., filter="data")` combinada com validação explícita `is_relative_to(destino)`, e bloqueio de entradas absolutas, `..` e symlinks externos em `.zip`, aplicando permissão `0o755` em POSIX.
  - Resolução multiplataforma de comandos no Windows: resolve shims `.cmd`/`.bat` (ex.: `npx.cmd`, `claude.cmd`, `codex.cmd`, `gemini.cmd`, `agy.cmd` em `%APPDATA%\npm`) para invocação compatível com `asyncio.create_subprocess_exec` (via `cmd.exe /d /c` quando o alvo for `.cmd`/`.bat`) e aplica `creationflags=subprocess.CREATE_NO_WINDOW` em processos filhos Windows para evitar janela preta de console em builds `console=False`.
- **`editor/ia/politica_permissoes_acp.py`**: módulo puro e determinístico (*fail-closed*) que desembrulha o nome real da ferramenta antes da decisão — tratando tanto `call_mcp_tool` com `rawInput={"ServerName": "editor-aresta...", "ToolName": "aresta_..."}` quanto nomes prefixados (`mcp__editor-aresta__aresta_...`) ou diretos —, valida isolamento multi-janela negando chamadas MCP cujo argumento `id_croqui` divirja do `id_croqui` vinculado à sessão da janela, classifica em `PERMITIR`, `CONFIRMAR_USUARIO` (`aresta_criar_pull_request`) ou `NEGAR` e escolhe o `optionId` correspondente exclusivamente via `PermissionOption.kind` (`allow_once`/`reject_once`). Também encapsula o ciclo de vida do diretório `cwd` isolado da sessão com cópia controlada de anexos.
- **`editor/ia/cliente_acp.py`**: encapsula o transporte ACP (`acp.spawn_agent_process` do SDK `agent-client-protocol`) em uma thread de background (`QThread` + event loop `asyncio` dedicado), desacoplado por um protocolo `FabricaConexaoAcpProtocolo` para que os testes usem um `ServidorAcpFake` determinístico em memória sem lançar processos externos reais. Emite sinais Qt granulares (coalescidos para manter `< 8 ms` na UI thread), gerencia aquecimento paralelo, negociação `mcpCapabilities.http` vs. `--mcp-bridge` (injetando `ARESTA_MCP_PORTA=<porta_janela>` e `ARESTA_DIRETORIO_DADOS` se customizado no `env` da entrada `stdio` em `session/new`), `authenticate` / `--login`, `session/set_model`, `session/cancel` e encerramento cooperativo.
- **`editor/ia/gerenciador_agente_ia.py`**: coordena o ciclo de vida das sessões ACP no nível do aplicativo (`ControladorAplicativo`), mantendo o processo ACP aquecido compartilhado quando configurado, isolando 1 sessão por janela (`id_croqui` injetado no contexto), criando sessões descartáveis sob demanda para o `PublishDialog` (computando diff textual truncado e exclusão de binários/caches pesados integralmente em worker de background fora da thread Qt, com cancelamento e desconexão seguros em `reject()`/`accept()`/`closeEvent`), realizando *handoff* da sessão + transcript da `TelaDeCarregamento` para a `JanelaPrincipal` (com limpeza garantida em `_encerrar_recursos_janela()` — inclusive sob `_forcar_fechamento=True` — e em `reject()`/`closeEvent` da `TelaDeCarregamento`), e rastreando comandos originados de `tools/call` no `GerenciadorHistorico` (`QUndoStack`) para suportar **"Desfazer ações deste turno"** e **"Desfazer alterações parciais"**.

### 2. Layout do Painel Direito (`PainelAgenteIa`) em `QDockWidget`

Usamos `QDockWidget` ancorado em `Qt.DockWidgetArea.RightDockWidgetArea` (mesmo padrão arquitetural de `WidgetSaidaCompilacao` em `BottomDockWidgetArea`), não flutuante e com largura mínima confortável (`340 px`):
- Alternativa considerada: `QSplitter` no `container_central`. Descartada porque `QDockWidget` já integra nativamente redimensionamento horizontal no `QMainWindow` sem alterar a hierarquia `container_central -> stack` esperada por testes existentes.
- Ação única `self.acao_agente_ia` (checkable) na `toolbar_superior` controla a visibilidade e persiste `painel_agente_visivel` via `preferencias_ia.py`. O botão legado `acao_mcp` sai da toolbar principal, mas o método `_exibir_conexao_mcp()` e o `DialogoConexaoMcp` continuam ativos e acessíveis no menu de configurações do cabeçalho do `PainelAgenteIa`.

### 3. Modo `--mcp-bridge`, Empacotamento de Skills/`croqui.proto` e Smoke Test

- Em `editor/main.py`, o despacho de `--mcp-bridge` ocorre no topo do módulo / entrada CLI **antes** de `configurar_ambiente_plataforma()` e **antes** de importar `PySide6.QtWidgets`, reconfigurando também `sys.stdin` (além de `stdout`/`stderr`) para UTF-8 (`errors="replace"`) e invocando `editor.mcp.bridge.executar_ponte_stdio(timeout=180.0)` para suportar operações longas (`aresta_criar_pull_request`, `aresta_particionar_pdf_croqui`).
- Incluímos `import acp` em `_validar_dependencias_internas_smoke()` (`editor/main.py`) para verificar o empacotamento do SDK ACP nos smoke tests de CI.
- Definimos a constante canônica `SKILLS_DOMINIO_CROQUI` com as 7 skills de croqui em `editor/mcp/ferramentas_conhecimento.py` (reaproveitada por `editor/build.py` — inclusive `gerar_tarball_codigo_fonte` — e `EditorAresta.spec`):
  - Resolvemos tanto `dir_skills` quanto `caminho_proto` (`croqui.proto`) em desenvolvimento, PyInstaller (`Path(sys._MEIPASS) / "skills_croqui"` e `Path(sys._MEIPASS) / "aresta_api" / "proto" / "croqui.proto"`) e Flatpak (`/app/share/aresta-editor/.agents/skills` e `/app/share/aresta-editor/aresta_api/proto/croqui.proto`).
  - No `editor/flatpak/com.arestaclimb.Editor.yaml`, copiamos **estritamente** as 7 skills de croqui (excluindo `openspec*` e `triagem-de-feedbacks`) e estendemos a limpeza final para remover tanto `*_test.py` quanto `*_fake.py` em `/app/share/aresta-editor`.

### 4. Retenção Segura Durante Salvamento e Rastreamento de Undo por Turno

- **Retenção sem deadlock na fronteira `DespachanteQt` / `ServidorMCP`**: em vez de usar `executar_ou_agendar_mutacao` (*fire-and-forget*, incompatível com retorno JSON-RPC síncrono), `DespachanteQt` expõe uma barreira `threading.Event` (`_salvamento_livre`, inicialmente setada). Quando `JanelaPrincipal` inicia salvamento assíncrono (`_salvando = True`), limpa o evento (`pausar_durante_salvamento()`); ao concluir (`_on_salvar_sucesso`/`_on_salvar_erro` / `salvamento_finalizado`), libera (`retomar_apos_salvamento()`). Qualquer chamada MCP originada de thread worker aguarda fora da thread Qt (`_salvamento_livre.wait(timeout=...)`) antes de enfileirar a execução no loop Qt — eliminando corrida com `_recarregar_dados_apos_salvamento()` e sem risco de deadlock.
- **Instrumentação de origem de comandos no `GerenciadorHistorico` (`editor/core/historico.py`)**: durante o despacho de `tools/call` no `ServidorMCP`, ativa-se um marcador de escopo (`contexto_execucao_mcp`) no `GerenciadorHistorico`. Cada comando empilhado (ou mesclado via `mergeWith`) registra se foi originado pelo MCP/agente ou por edição humana, e um contador/lista de eventos permite ao `GerenciadorAgenteIa` saber com exatidão se houve edição humana intercalada ou se o usuário já recuou `pilha.index()` abaixo de `indice_inicio_turno` antes de executar **"Desfazer ações deste turno"** ou **"Desfazer alterações parciais"**.
- **Desacoplamento `coleta_de_betas` ↔ `editor/views`**: `PainelCuradoriaBetas` recebe callback opcional `ao_solicitar_avaliacao_ia: Callable[[str], Any] | None = None` (mesmo padrão de `ao_solicitar_conexao_mcp`), mantendo `coleta_de_betas` desacoplado de `editor.views`.

### 5. Observabilidade Sentry com Sanitização Estrita

- Em `editor/core/telemetria.py`:
  - Ampliamos `_PADRAO_TOKENS_SENSIVEIS` para também redigir `ya29\.[A-Za-z0-9._-]+`, `Bearer\s+[A-Za-z0-9._~+/=-]+`, `sk-[A-Za-z0-9_-]{16,}` e `AIza[A-Za-z0-9_-]{20,}`.
  - Adicionamos `reportar_erro_acp(erro, *, etapa, agente_id="", codigo_saida=None, categoria_falha="protocolo", id_croqui="", falha_rede_registry=False)`:
    - Força `origem="interna_editor"` para todas as falhas locais do ACP (`handshake`, `protocolo`, `crash`, `timeout`, `sha256`, `extracao`, `ferramenta`), impedindo que `classificar_erro` descarte `"handshake"` ou `TimeoutError` como `externa_ambiental`. Usa `origem="externa_ambiental"` exclusivamente quando `falha_rede_registry=True` (offline/HTTP transitório ao consultar o ACP Registry).
    - Constrói uma exceção limpa `ErroAcpSanitizado(f"Falha ACP [{etapa}] ({agente_id}): {resumo_seguro}")` **sem** reutilizar o `__traceback__` original nem `str(erro)` bruto — evitando vazamento de `f_locals` (prompts, respostas, trechos de PDF, `stderr`) com `include_local_variables=True` / `send_default_pii=True`.
    - Aceita exclusivamente campos técnicos seguros no contexto e remove chaves sensíveis (`prompt`, `mensagem_usuario`, `resposta`, `conteudo_pdf`, `stderr_bruto`, `token`, `api_key`).

## Risks / Trade-offs

- **Diferenças sutis entre os 46 agentes do ACP Registry** → Mitigado adotando o SDK oficial `agent-client-protocol`, tratando capacidades declaradas dinamicamente (`mcpCapabilities.http`, `promptCapabilities.image`, `availableModels`, `_meta.antigravity`) e fornecendo fallback automático via `--mcp-bridge` para agentes `stdio`-only.
- **Testes de `area_principal_test.py` esperando `acao_mcp` na toolbar** → Mitigado mantendo `_exibir_conexao_mcp()` e atualizando os testes da toolbar para validar o novo fluxo unificado (`acao_agente_ia` na toolbar + acesso a `DialogoConexaoMcp` pelo painel do agente).
- **Concorrência entre threads Qt e loop `asyncio` do cliente ACP** → Mitigado isolando 100% do `asyncio` dentro do worker de background e atravessando a fronteira para a UI exclusivamente via `Signal` com conexão enfileirada (`QueuedConnection`), além de garantir encerramento cooperativo determinístico no `closeEvent` e nos fixtures de teste.
- **Arquivos temporários de anexos e `cwd` isolado** → Mitigado limpando deterministicamente a pasta temporária da sessão no encerramento da janela/sessão e sanitizando nomes de arquivo na cópia de anexos.
