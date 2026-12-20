# Proposal

> **Governança PEA:** Implementação autorizada pela **PEA-0027** (*Assistente de IA Embutido no Editor Aresta via ACP e MCP*), aprovada e integrada na `main` do `aresta_api` (commit `62121f4`).

## Why

O Editor Aresta já possui um servidor local MCP completo com 47 ferramentas para edição de croquis, conversão de PDFs e curadoria de betas, mas hoje apenas usuários técnicos conseguem aproveitar esse potencial configurando ferramentas externas de programação em janelas separadas. Precisamos trazer a conversa com agentes de IA diretamente para dentro do Editor Aresta usando os recursos e contas do próprio colaborador (custo zero de servidor/API para o projeto), de forma 100% opcional, segura, offline-friendly e reversível via `Ctrl+Z`.

## What Changes

- **Motor ACP e Catálogo Oficial (`editor/ia/`)**:
  - Adoção do SDK Python oficial `agent-client-protocol` (`spawn_agent_process`) e consumo do **ACP Registry oficial** (`registry.json`) com cache local, detecção automática de CLIs locais (`agy`, `claude`, `codex`, `gemini`, `opencode`, `cursor`, `npx`, `uvx`) e download verificado por SHA-256 em 1 clique para agentes distribuídos como binário nativo (destacando o **Google Antigravity** gratuito com conta Google).
  - Aquecimento paralelo do processo ACP na inicialização do editor em thread dedicada (preservando o orçamento de `< 8 ms` na thread principal Qt).
  - Conexão automática ACP ↔ MCP (HTTP local quando `mcpCapabilities.http=true` ou ponte `stdio` via flag `--mcp-bridge` no executável empacotado).
  - Política de permissões *fail-closed* (`politica_permissoes_acp.py`) com `cwd` isolado contendo apenas arquivos anexados pelo usuário: auto-aprova ferramentas reversíveis do `editor-aresta` e busca web somente-leitura, exige confirmação explícita no chat para ações externas irreversíveis (`aresta_criar_pull_request`) e bloqueia automaticamente terminal, escrita direta em disco, browser e outros servidores MCP.
  - Gerenciamento multi-janela e multi-sessão (`gerenciador_agente_ia.py`) com *handoff* contínuo da Tela de Abertura para a `JanelaPrincipal`, rastreamento de comandos no `QUndoStack` para o botão *"Desfazer ações deste turno"* / *"Desfazer alterações parciais"* e integração com a retenção segura durante salvamento.
- **Interface Gráfica Qt Nativa (sem `QtWebEngine`)**:
  - Novo painel lateral direito `PainelAgenteIa` (`editor/views/painel_agente_ia.py`) aberto por padrão no primeiro uso (com persistência da preferência aberto/fechado), área central de convite/conexão guiada quando desconectado, chat com streaming, cards de ferramentas, anexos multimodais (PDF, imagens, GPX), seletor de modelo (`availableModels`), botão *"Nova conversa"*, indicador de uso de contexto (`usage_update`), confirmação inline de `aresta_criar_pull_request`, botão **Parar** (`session/cancel`) e estados explícitos de erro/offline.
  - Unificação na toolbar da `JanelaPrincipal` em um único botão alternável **`Agente IA`** (movendo o acesso a `DialogoConexaoMcp` para o cabeçalho/menu de configurações do próprio painel).
  - Fluxo **"Criar croqui com IA / a partir de PDF"** na `TelaDeCarregamento` com continuidade de sessão ao abrir a `JanelaPrincipal`.
  - Botão **"Avaliar Betas com IA"** no `PainelCuradoriaBetas` disparando o prompt contextualizado diretamente no `PainelAgenteIa`.
  - Botão sob demanda **"Gerar com IA"** no `PublishDialog` rodando uma sessão ACP descartável em segundo plano com o resumo das alterações para sugerir título e descrição da PR.
- **Empacotamento, Skills e Flatpak**:
  - Flag `--mcp-bridge` em `editor/main.py` (antes de imports Qt e com `stdin`/`stdout`/`stderr` em UTF-8) reaproveitando `editor/mcp/bridge.py` com timeout adequado para operações longas (`180 s`) e propagação de `ARESTA_MCP_PORTA` por janela.
  - Empacotamento estrito das 7 skills de domínio de croqui (`.agents/skills/`) e de `aresta_api/proto/croqui.proto` nos builds PyInstaller (Windows/macOS), tarball de código-fonte (`editor/build.py`) e Flatpak (Linux, removendo `*_test.py` e `*_fake.py`), com resolução congelada em `editor/mcp/ferramentas_conhecimento.py`.
  - Sandbox do Linux Flatpak mantido 100% fechado (sem `--talk-name=org.freedesktop.Flatpak`), rodando binários oficiais do ACP Registry dentro da pasta gravável interna.
- **Observabilidade e Testes**:
  - Reporte sanitizado ao Sentry (`editor/core/telemetria.py`: `reportar_erro_acp`) forçando `origem="interna_editor"` para falhas locais do ACP (evitando silenciamento de handshake/timeout pelo classificador de rede), usando exceção sintetizada sem `f_locals` e ampliando redação de tokens (`ya29.*`, `Bearer`, `sk-*`, `AIza*`).
  - Bibliotecas de Fakes determinísticos (`registro_acp_fake.py`, `servidor_acp_fake.py`) e cobertura comportamental 100% em TDD (incluindo criação de `editor/views/publish_dialog_test.py`).

## Capabilities

### New Capabilities
- `editor-agente-ia-acp`: Integração completa de assistente de IA embutido no Editor Aresta via protocolo ACP (SDK `agent-client-protocol` + ACP Registry com download SHA-256 e detecção local), aquecimento paralelo, jaula de segurança *fail-closed*, painel lateral de chat Qt nativo, fluxo inicial de criação de croqui a partir de PDF com *handoff* de sessão, Undo por turno, cancelamento cooperativo e observabilidade sanitizada no Sentry.

### Modified Capabilities
- `editor-controle-mcp`: Adiciona modo CLI `--mcp-bridge` no executável empacotado, empacotamento das 7 skills de domínio do croqui nos builds distribuídos (com resolução congelada em `ferramentas_conhecimento.py`) e acesso ao diálogo `DialogoConexaoMcp` a partir do menu do painel do Agente na `JanelaPrincipal`.
- `editor-area-principal`: Adiciona o painel lateral direito retrátil `PainelAgenteIa` (aberto por padrão no primeiro uso com memória da preferência) e consolida o botão alternável `Agente IA` na barra de ferramentas superior.
- `curation-panel`: Adiciona botão **"Avaliar Betas com IA"** na seção `1. Betas Não Scorados` despachando o prompt contextualizado da skill `avaliar_betas_croqui` diretamente para o `PainelAgenteIa`.
- `editor-submissao-sugestoes`: Adiciona botão sob demanda **"Gerar com IA"** no `PublishDialog` para sugerir título e descrição da Pull Request via sessão ACP descartável em segundo plano com resumo do diff e do histórico local.

## Impact

- **Dependências (`pyproject.toml`)**: adição de `agent-client-protocol` ao grupo `editor` (apenas `pydantic>=2.7` como dependência base, já presente via `fastapi`).
- **Módulos novos**: pacote `editor/ia/` (`preferencias_ia.py`, `catalogo_acp.py`, `politica_permissoes_acp.py`, `cliente_acp.py`, `gerenciador_agente_ia.py`, `registro_acp_fake.py`, `servidor_acp_fake.py` e seus respectivos `*_test.py`) e `editor/views/painel_agente_ia.py` (+ `painel_agente_ia_test.py`).
- **Módulos alterados**: `editor/main.py`, `editor/mcp/bridge.py`, `editor/mcp/despachante.py`, `editor/mcp/servidor.py`, `editor/mcp/ferramentas_conhecimento.py`, `editor/core/historico.py`, `editor/core/telemetria.py`, `editor/build.py`, `editor/EditorAresta.spec`, `editor/flatpak/com.arestaclimb.Editor.yaml`, `editor/legacy_views/area_principal.py`, `editor/legacy_views/tela_de_carregamento.py`, `coleta_de_betas/curadoria/painel_curadoria.py`, `editor/views/publish_dialog.py`, `editor/controllers/publish_controller.py`.
- **Contratos `aresta_api`**: nenhum contrato `.proto`, `.sql` ou `openapi` alterado (apenas atualização do ponteiro do submódulo `aresta_api` para o commit `62121f4` com a `PEA-0027` aprovada).
