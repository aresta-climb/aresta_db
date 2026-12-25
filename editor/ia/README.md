<!-- SPDX-License-Identifier: MPL-2.0 -->
<!-- Copyright (C) 2026 Aresta Climb Contributors -->

# Assistente de IA Embutido via ACP + MCP (`editor/ia`)

Este pacote implementa a arquitetura *Library-First* do assistente de Inteligência Artificial embutido no **Editor Aresta Desktop** (PEA-0027). A integração utiliza o **Agent Client Protocol (ACP)** via SDK oficial `agent-client-protocol` para conversar com agentes externos autenticados pela própria conta da pessoa usuária (como **Google Antigravity** em destaque, além de outros agentes do ACP Registry ou comando customizado), delegando **toda leitura e edição de croquis** ao **Servidor MCP** local do Editor.

## Arquitetura

```mermaid
flowchart TD
    UI["PainelAgenteIa / TelaDeCarregamento / PublishDialog (Qt UI Thread)"]
    GER["GerenciadorAgenteIa (Orquestrador de Sessões e Handoff)"]
    CAT["GestorCatalogoAcp (ACP Registry, Detecção Local e SHA-256)"]
    PREF["RepositorioPreferenciasIa (Preferências Persistidas)"]
    POL["PoliticaPermissoesAcp (Jaula Fail-Closed e cwd Isolado)"]
    CLI["ClienteAcp (QThread + asyncio sobre agent-client-protocol)"]
    AG["Subprocesso Agente ACP (ex.: agy acp)"]
    BRIDGE["editor/main.py --mcp-bridge (stdio UTF-8 sem PySide6)"]
    MCP["ServidorMCP Local + DespachanteQt (Barreira de Salvamento)"]
    HIST["GerenciadorHistorico (QUndoStack + Origem MCP)"]

    UI --> GER
    GER --> CAT
    GER --> PREF
    GER --> POL
    GER --> CLI
    CLI <--> AG
    AG -->|HTTP direto ou stdio| BRIDGE
    BRIDGE --> MCP
    AG -.->|mcpCapabilities.http| MCP
    MCP --> HIST
```

## Módulos e Responsabilidades

| Módulo | Responsabilidade | Biblioteca de Teste / Fake |
| :--- | :--- | :--- |
| `preferencias_ia.py` | Persistência em JSON de `painel_agente_visivel` (padrão `True`), `agente_selecionado_id`, `agente_comando_customizado` e `modelo_preferido`. | `preferencias_ia_test.py` |
| `catalogo_acp.py` | Leitura do ACP Registry oficial com cache local offline, detecção local multiplataforma, resolução de shims `.cmd`/`.bat` e `CREATE_NO_WINDOW` no Windows, isolamento estrito no Linux Flatpak (`/.flatpak-info`), download com verificação SHA-256 obrigatória e extração segura de `.zip`/`.tar.gz`. | `catalogo_acp_test.py` + `registro_acp_fake.py` (`registro_acp_fake_test.py`) |
| `politica_permissoes_acp.py` | Jaula de segurança *fail-closed*: desembrulha `call_mcp_tool` e prefixos `mcp__*`, bloqueia cruzamento de `id_croqui` entre janelas, aprova automaticamente apenas ferramentas reversíveis do `editor-aresta` e busca web somente-leitura, exige confirmação explícita para `aresta_criar_pull_request`, rejeita terminal/disco/browser/outros MCPs e gerencia o diretório `cwd` isolado com anexos copiados sob controle. | `politica_permissoes_acp_test.py` |
| `cliente_acp.py` | Cliente ACP em `QThread` + `asyncio` (zero bloqueio na UI thread) usando `asyncio.create_subprocess_exec` + `acp.connect_to_agent` (suportando `creationflags=CREATE_NO_WINDOW` no Windows sem quebrar o transporte do SDK): handshake `initialize`, negociação `mcpCapabilities.http` vs. `--mcp-bridge` (propagando `ARESTA_MCP_PORTA` e `ARESTA_DIRETORIO_DADOS`), autenticação (`authenticate` / `--login`), `session/new`, `session/prompt` multimodal, `session/set_model`, `session/cancel` e eventos `session/update`. | `cliente_acp_test.py` + `servidor_acp_fake.py` (`servidor_acp_fake_test.py`) + `agente_acp_smoke.py` (`agente_acp_smoke_test.py`) |
| `gerenciador_agente_ia.py` | Coordena o processo ACP compartilhado aquecido em paralelo na inicialização, sessões isoladas por janela, *handoff* contínuo da `TelaDeCarregamento` para a `JanelaPrincipal`, cálculo de diff textual truncado em background para o `PublishDialog` (excluindo binários e caches pesados) e rastreamento preciso de *"Desfazer ações deste turno"* / *"Desfazer alterações parciais"* via `GerenciadorHistorico`. | `gerenciador_agente_ia_test.py` |
| `agente_acp_smoke.py` | Servidor ACP mínimo real sobre `stdio` (`acp.run_agent`, zero `PySide6`) acionável também via `--acp-smoke-agent` no executável empacotado, usado nos testes de fumaça ponta a ponta de MCP HTTP, ponte `--mcp-bridge`, permissões *fail-closed* e *handoff*. | `agente_acp_smoke_test.py` + `smoke_integracao_acp_mcp_test.py` |

## Garantias de Segurança, Performance e Observabilidade

- **Jaula Fail-Closed**: o Editor não expõe capabilities `fs` nem `terminal` no handshake ACP e rejeita automaticamente qualquer solicitação de permissão fora da allowlist do `editor-aresta` e busca web somente-leitura. A criação de Pull Request (`aresta_criar_pull_request`) sempre exige confirmação humana explícita no chat.
- **Isolamento em Flatpak**: dentro de `/.flatpak-info`, o Editor não sonda o `PATH` do host e não usa `--talk-name=org.freedesktop.Flatpak`; binários são baixados e validados por SHA-256 exclusivamente dentro do diretório de dados do próprio sandbox.
- **Ponte `--mcp-bridge` leve**: despachada no topo de `editor/main.py` antes de qualquer importação de `PySide6`, com `stdin`/`stdout`/`stderr` em UTF-8 e timeout de `180 s`.
- **Concorrência segura com salvamento**: o `DespachanteQt` aplica uma barreira `threading.Event` fora da thread Qt enquanto um salvamento de croqui está em andamento, evitando corridas sem congelar a interface.
- **Telemetria sanitizada**: falhas operacionais do ACP são reportadas via `reportar_erro_acp` em `editor/core/telemetria.py`, anexando `pilha_sanitizada` (`arquivo_relativo:linha em funcao`) sem jamais inspecionar `f_locals`, tokens (`ya29.*`, `Bearer`, `sk-*`, `AIza*`), caminhos pessoais ou conteúdo privado do chat.
- **UX unificada sob `--habilitar-acp`**: tanto a `TelaDeCarregamento` (via botão alternável `Assistente de IA`) quanto a `JanelaPrincipal` (via dock direito `PainelAgenteIa`) oferecem os modos **Chat no Editor** (ACP) e **Agente Externo (MCP)** (`WidgetConexaoMcp` embutido) no mesmo painel lateral, sem modais redundantes sobrepostos; sem a flag experimental, a experiência de produção (`DialogoConexaoMcp`) permanece inalterada.
