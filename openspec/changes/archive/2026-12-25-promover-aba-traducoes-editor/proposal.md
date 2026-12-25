# Proposal

## Why

Com a estabilização dos bloqueadores, UX fluida com Undo/Redo, persistência 100% em background e otimização de performance concluídas na PR 1 (`estabilizar-ux-traducoes-editor`), a funcionalidade de Traduções (`page:traducoes`, `Croqui.idioma_original`, tarefa de traduções no Painel de Qualidade e ferramentas MCP de tradução) está pronta para ser promovida de recurso experimental para funcionalidade estável padrão do Editor Desktop Aresta.

Em conformidade com o Princípio VIII (corte limpo sem fallbacks legados) e com os novos padrões de qualidade do repositório, esta PR 2 remove integralmente a flag `--habilitar-traducoes` (`FlagsExperimentais.traducoes` e `incluir_traducoes`) mantendo apenas `acp` e `navegacao` experimentais, e adiciona cobertura permanente de Traduções tanto ao **Robô Caótico** (`editor/caos/`) quanto ao **Smoke Test pós-build** (`editor/release_tools/smoke_test_pacote.py`).

**Governança:** Coberto pela **`PEA-0023`** aprovada e integrada na `main` (`aresta_api/peas/PEA-0023-internacionalizacao-global-ui-e-croquis.md`), sem alterações de contrato em `aresta_api`.

## What Changes

- **Corte limpo da flag `--habilitar-traducoes` (**BREAKING** na CLI experimental)**:
  - Remoção de `FLAG_HABILITAR_TRADUCOES`, `FlagsExperimentais.traducoes` e do gate `idioma_original` em `campos_ocultos_croqui()` (`editor/core/flags_experimentais.py`), preservando apenas `acp` (`--habilitar-acp`) e `navegacao` (`--habilitar-navegacao`), além do atalho `--habilitar-experimentais`.
  - Remoção de `incluir_traducoes` e `TAREFAS_TRADUCOES_QUALIDADE` em `editor/core/avaliador_nota_qualidade.py`, `editor/core/carregador_croqui.py`, `editor/views/widget_painel_qualidade.py` e `editor/mcp/ferramentas_conhecimento.py`: `etapa2_traducoes_croqui` passa a ser sempre avaliada por padrão.
  - Exposição padrão da aba **Traduções** (`page:traducoes`, `acao_nav_traducoes`), do campo `Croqui.idioma_original` (Dados e MCP) e das ferramentas MCP `aresta_listar_traducoes_pendentes` e `aresta_salvar_traducoes_croqui` (`editor/legacy_views/area_principal.py`, `editor/mcp/registro_ferramentas.py`), sem necessidade de flag de CLI.
  - Atualização da documentação (`editor/README.md` e `editor/views/README.md`) e de todos os testes afetados.
- **Integração completa ao Robô Caótico (`editor/caos/`)**:
  - `oraculos_caos.py`: `calcular_hash_estado_modelo` passa a incluir digest determinístico de `model.obter_traducoes_em_memoria()`, auditando simetria de Undo/Redo e Princípio VIII também sobre traduções.
  - `fabrica_dataset_caos.py`: `criar_croqui_normal` e `criar_croqui_toxico` passam a declarar `idioma_original = "pt-BR"` e semear sidecars `i18n/` (incluindo `en` e `ar` RTL, com estados `humano`, `ia` e `desatualizada`).
  - `motor_robo_caotico.py`: inclusão da aba `7` (`pagina_traducoes`) em `trocar_aba` e nova ação `interagir_editor_traducoes` na Fase B (troca de idioma/filtro/busca, edição válida/inválida, aprovação humana e limpeza de tradução), validando simetria total de Undo/Redo e integridade do diário.
- **Cobertura no Smoke Test pós-build (`editor/release_tools/smoke_test_pacote.py`)**:
  - `preparar_ambiente_smoke_test` passa a gravar `idioma_original: pt-BR` e `resumo` no croqui oficial de fumaça.
  - `executar_smoke_test_pacote` passa a exercitar `aresta_listar_traducoes_pendentes` -> `aresta_salvar_traducoes_croqui` (`en` e `ar`) -> `aresta_focar_elemento("page:traducoes/ar")` + `aresta_capturar_canvas({"alvo": "traducoes"})` -> `aresta_salvar`, verificando a geração dos artefatos compilados `traducoes/en.binarypb` e `traducoes/ar.binarypb` no binário empacotado (sem importar PySide6 no orquestrador).

## Capabilities

### New Capabilities

_(Nenhuma nova capability raiz.)_

### Modified Capabilities

- `editor-flags-experimentais`: Remove `--habilitar-traducoes` / `traducoes`, restringindo flags experimentais a `acp` e `navegacao`.
- `editor-area-principal`: Promove a aba `Traduções` (`page:traducoes`) para visível e habilitada por padrão na barra lateral e no roteamento de foco.
- `editor-controle-mcp`: Promove `idioma_original`, `aresta_listar_traducoes_pendentes`, `aresta_salvar_traducoes_croqui` e a tarefa de traduções em `aresta_avaliar_qualidade` para o catálogo padrão estável.
- `painel-nota-qualidade-croqui`: Remove o gate `incluir_traducoes`, avaliando `etapa2_traducoes_croqui` sempre por padrão (mantendo apenas `incluir_navegacao` condicional).

## Impact

- **Flags e Qualidade**: `editor/core/flags_experimentais.py`, `editor/core/avaliador_nota_qualidade.py`, `editor/core/carregador_croqui.py`, `editor/views/widget_painel_qualidade.py`.
- **UI Principal e MCP**: `editor/legacy_views/area_principal.py`, `editor/mcp/ferramentas_conhecimento.py`, `editor/mcp/registro_ferramentas.py`.
- **Testes de Caos e Smoke Pós-Build**: `editor/caos/oraculos_caos.py`, `editor/caos/fabrica_dataset_caos.py`, `editor/caos/motor_robo_caotico.py`, `editor/release_tools/smoke_test_pacote.py`.
- **Documentação e Testes**: `editor/README.md`, `editor/views/README.md` e respectivos `*_test.py` espelhados 1:1.
