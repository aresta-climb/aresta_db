## 1. Skill Empacotada `traduzir_croqui`, Filtro MCP e Link no Painel de Qualidade

- [x] 1.1 Criar `.agents/skills/traduzir_croqui/SKILL.md`, registrar `"traduzir_croqui"` em `editor/mcp/skills_dominio.py`, `editor/build.py` e `editor/flatpak/com.arestaclimb.Editor.yaml`, atualizando `skills_dominio_test.py` e `ferramentas_conhecimento_test.py` (TDD Red -> Green)
- [x] 1.2 Adicionar parâmetros opcionais `uid` e `campo` em `aresta_listar_traducoes_pendentes` (`editor/mcp/ferramentas_traducao.py`) com testes TDD em `ferramentas_traducao_test.py` (100% de cobertura)
- [x] 1.3 Atualizar `etapa2_traducoes_croqui` em `editor/core/avaliador_nota_qualidade.py` para registrar `skills_recomendadas=("traduzir_croqui",)` e apontar a ação rápida para `page:traducoes/<primeiro_idioma_pendente>`, atualizando `avaliador_nota_qualidade_test.py`

## 2. Núcleo Puro Inline, Popover Clicável no Editor de Dados e Foco `page:traducoes/<idioma>/<uid>/<campo>`

- [x] 2.1 Adicionar `resolver_chave_traducao_campo`, `diagnosticar_campo_todos_idiomas`, `gerar_prompt_mcp_traducao_croqui` e `gerar_prompt_mcp_traducao_campo` em `editor/core/traducoes_croqui.py` com testes comportamentais em `traducoes_croqui_test.py` (cobrindo as 10 entidades e 100% de cobertura)
- [x] 2.2 Criar `editor/views/componentes/botao_traducoes_inline.py` (`BotaoTraducoesInline` + `PopoverTraducoesInline`) com testes espelhados 1:1 em `editor/views/componentes/botao_traducoes_inline_test.py` (status reativo `O(8)`, popover com RTL em `ar`, navegação `page:traducoes/<idioma>/<uid>/<campo>`, botão ACP/MCP e teardown limpo)
- [x] 2.3 Acoplar `BotaoTraducoesInline` ao `CardCampo` em `editor/views/widget_editor_dados.py` (repassando `habilitar_acp` e callbacks de IA/MCP a partir de `PaginaDados` em `area_principal.py`) com testes em `widget_editor_dados_test.py`
- [x] 2.4 Estender `WidgetEditorTraducoes.aplicar_contexto(uri)` para suportar `page:traducoes/<idioma>/<uid>/<campo>` (selecionando idioma e campo exato mesmo sob filtro/busca) com testes em `widget_editor_traducoes_test.py`

## 3. Banner ACP + MCP na Aba Traduções

- [x] 3.1 Adicionar banner contextual de tradução assistida por IA em `editor/views/widget_editor_traducoes.py` (`✨ Traduzir pendentes com IA` sempre todos os idiomas com ACP ativo, `🔌 Conectar Agente (MCP)...` sem ACP e `📋 Copiar Prompt MCP` sempre disponível, com limpeza ordenada do timer em `encerrar_recursos`) e conectar em `PaginaTraducoes` (`editor/legacy_views/area_principal.py`), cobrindo 100% em `widget_editor_traducoes_test.py`

## 4. Jornada E2E, Robô Caótico, Smoke Test Pós-Build e Validação Final

- [x] 4.1 Adicionar teste de jornada ponta a ponta em `editor/legacy_views/area_principal_test.py` (Painel de Qualidade -> `page:traducoes/<idioma_pendente>`, pílula/popover inline na aba Dados -> `page:traducoes/<idioma>/<uid>/<campo>`, despacho ACP/MCP e teardown limpo)
- [x] 4.2 Integrar a cópia de prompt MCP na ação `interagir_editor_traducoes` em `editor/caos/motor_robo_caotico.py` e validar no Robô Caótico (`motor_robo_caotico_test.py`)
- [x] 4.3 Atualizar `editor/release_tools/smoke_test_pacote.py` e `smoke_test_pacote_test.py` para validar `aresta_ler_skill("traduzir_croqui")` e o filtro `uid`/`campo` em `aresta_listar_traducoes_pendentes` no binário real (preservando isolamento sem PySide6) e atualizar `editor/views/README.md`
- [x] 4.4 Executar `ruff format --check .`, `ruff check .`, `scripts/validador_cabecalhos.py`, `mypy editor scripts serving`, `editor/arquitetura_mvc_test.py`, suíte completa de testes com 100% de cobertura nos módulos alterados, sincronizar specs e arquivar a mudança OpenSpec
