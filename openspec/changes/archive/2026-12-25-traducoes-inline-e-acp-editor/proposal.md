# Proposal

## Why

Com a aba **Traduções** promovida a recurso estável padrão do Editor Desktop Aresta (`PEA-0023`), dois atritos práticos ainda dificultam o fluxo diário de editores e colaboradores:

1. **Conferência inline na aba Dados**: ao editar textos originais em `WidgetEditorDados` (como `resumo`, páginas Markdown, descrições de setores e vias), o autor não vê o estado das traduções daquele campo sem trocar de aba.
2. **Automação assistida por IA (ACP e MCP externo)**: diferente da aba **Betas** (`PainelCuradoria`, que já oferece `"✨ Avaliar Betas com IA"`, `"🔌 Conectar Agente (MCP)..."`, `"📋 Copiar Prompt MCP"` e skills dedicadas), a aba **Traduções** ainda não oferece um fluxo guiado em 1 clique para o agente traduzir todos os idiomas pendentes via ACP/MCP, nem uma skill de domínio empacotada (`traduzir_croqui`) com glossário de escalada e regras de integridade Markdown. Além disso, o link rápido do Painel de Qualidade (`etapa2_traducoes_croqui`) abre sempre no 1º idioma da lista em vez de direcionar para o primeiro idioma com pendências.

**Governança:** Coberto pelas propostas aprovadas e integradas na `main` **`PEA-0023`** (`aresta_api/peas/PEA-0023-internacionalizacao-global-ui-e-croquis.md`) e **`PEA-0027`** (`aresta_api/peas/PEA-0027-agente-ia-embutido-editor-acp.md`), sem alterações de contrato em `aresta_api`.

## What Changes

- **Skill empacotada `traduzir_croqui` e aprimoramento MCP/Qualidade**:
  - Criação de `.agents/skills/traduzir_croqui/SKILL.md` com fluxo passo a passo 100% via MCP (`aresta_listar_traducoes_pendentes` -> `aresta_salvar_traducoes_croqui`), glossário técnico de escalada nos 9 idiomas, preservação de nomes próprios/links/imagens Markdown e aproveitamento de `traducao_anterior` humana.
  - Registro de `"traduzir_croqui"` em `SKILLS_DOMINIO_CROQUI` (`editor/mcp/skills_dominio.py`), no manifesto Flatpak (`editor/flatpak/com.arestaclimb.Editor.yaml`) e em `etapa2_traducoes_croqui.skills_recomendadas` (`editor/core/avaliador_nota_qualidade.py`).
  - Adição dos filtros opcionais `uid` e `campo` em `aresta_listar_traducoes_pendentes` (`editor/mcp/ferramentas_traducao.py`) para consulta enxuta de um único campo nos 8 idiomas.
  - Aprimoramento da ação rápida de `etapa2_traducoes_croqui` no Painel de Qualidade para apontar diretamente ao primeiro idioma com pendências (`page:traducoes/<idioma_pendente>`).
- **Tradução inline com Popover clicável no `WidgetEditorDados` e foco preciso `page:traducoes/<idioma>/<uid>/<campo>`**:
  - Adição de funções puras em `editor/core/traducoes_croqui.py`: `resolver_chave_traducao_campo` (cobrindo toda a matriz de 10 entidades, incluindo `SecaoPaginas.conteudo` e modalidades `oneof` de `Escalada`) e `diagnosticar_campo_todos_idiomas` (`O(8)`, zero I/O).
  - Novo componente reutilizável `editor/views/componentes/botao_traducoes_inline.py` (`BotaoTraducoesInline` + `PopoverTraducoesInline`), acoplado ao cabeçalho do `CardCampo` no `WidgetEditorDados` apenas para campos traduzíveis preenchidos: exibe pílula reativa (`🌐 X/8`) e abre popover ao clicar listando os 8 idiomas com status, prévia (com RTL em `ar`), clique para abrir o campo exato na aba Traduções e ações `"✨ Traduzir este campo com IA"` (quando `--habilitar-acp`) / `"📋 Copiar Prompt MCP"`.
  - Extensão de `WidgetEditorTraducoes.aplicar_contexto(uri)` para suportar `page:traducoes/<idioma>/<uid>/<campo>` selecionando o idioma e o campo exato (limpando filtro/busca caso o campo esteja oculto).
- **Integração ACP + MCP na aba Traduções (`WidgetEditorTraducoes` + `PaginaTraducoes`)**:
  - `PaginaTraducoes` recebe `habilitar_acp=self.flags_experimentais.acp` e injeta os callbacks `ao_solicitar_traducao_ia` (`janela.abrir_e_enviar_prompt_agente_ia`) e `ao_solicitar_conexao_mcp` (`janela._exibir_conexao_mcp`), espelhando exatamente `PaginaBetas`.
  - Banner contextual exibido quando há pendências nos 8 idiomas-alvo com: **`✨ Traduzir pendentes com IA`** (sempre todos os idiomas pendentes, visível com ACP ativo), **`🔌 Conectar Agente (MCP)...`** (visível sem ACP) e **`📋 Copiar Prompt MCP`** (sempre disponível).
- **Testes E2E, Robô Caótico e Smoke Test pós-build**:
  - Jornada ponta a ponta cobrindo pílula/popover inline -> foco preciso `page:traducoes/<idioma>/<uid>/<campo>` -> banner ACP/MCP -> link do Painel de Qualidade.
  - Integração ao Robô Caótico (`motor_robo_caotico.py`) e verificação de `uid`/`campo` + skill `traduzir_croqui` no Smoke Test pós-build (`smoke_test_pacote.py`).

## Capabilities

### New Capabilities

_(Nenhuma nova capability raiz.)_

### Modified Capabilities

- `traducoes-croquis`: Adiciona tradução inline (pílula + popover clicável) no Editor de Dados, navegação `page:traducoes/<idioma>/<uid>/<campo>`, banner ACP/MCP na aba Traduções, skill empacotada `traduzir_croqui`, filtro `uid`/`campo` em `aresta_listar_traducoes_pendentes` e direcionamento do link do Painel de Qualidade para o primeiro idioma pendente.

## Impact

- **Domínio e Skills**: `.agents/skills/traduzir_croqui/SKILL.md`, `editor/mcp/skills_dominio.py`, `editor/core/traducoes_croqui.py`, `editor/core/avaliador_nota_qualidade.py`, `editor/mcp/ferramentas_traducao.py`.
- **UI**: `editor/views/componentes/botao_traducoes_inline.py` (novo módulo com `_test.py` espelhado), `editor/views/widget_editor_dados.py`, `editor/views/widget_editor_traducoes.py`, `editor/legacy_views/area_principal.py`.
- **Empacotamento, Caos e Smoke Test**: `editor/build.py`, `editor/flatpak/com.arestaclimb.Editor.yaml`, `editor/caos/motor_robo_caotico.py`, `editor/release_tools/smoke_test_pacote.py`, `editor/views/README.md`.
