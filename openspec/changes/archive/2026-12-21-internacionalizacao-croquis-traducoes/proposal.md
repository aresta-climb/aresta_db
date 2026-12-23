# Proposal

## Why

A **PEA-0023** (*Internacionalização Global do Aresta — 9 Idiomas na UI e Tradução Offline-First de Croquis*, aprovada e integrada na `main` de `aresta_api` no PR `#23`) estabelece o suporte completo à tradução offline-first do conteúdo dos croquis em 9 idiomas (`pt`, `en`, `es`, `fr`, `de`, `it`, `nl`, `ja`, `ar`). Hoje os arquivos de croquis no `aresta_db` não declaram seu `idioma_original`, quatro entidades traduzíveis ainda não possuem `uid` permanente nem saneamento contínuo (`Estacionamento`, `TrechoNavegacao`, `MarcoNavegacao` e `Patrocinador`), não existe infraestrutura de sidecars nem compilação dos pacotes binários leves `traducoes/<locale>.binarypb`, o `indice.binarypb` ainda carrega campos de resumo não utilizados por nenhum cliente (`ResumoCroqui.resumo` e `ResumoCroqui.descricao`), e o Editor Desktop / servidor MCP ainda não oferecem diagnóstico, revisão lado a lado nem persistência segura de traduções.

## What Changes

- **Submódulo `aresta_api`**: sincronizar com os novos contratos da PEA-0023 (`aresta-climb/aresta_api#34`, commit `4312dfb`), mantendo `get_db_version() == "v4"` (`AFETA_VERSAO_SERVING = False` por compatibilidade wire).
- **Biblioteca pura central (`editor/core/traducoes_croqui.py`)**: extração determinística de todos os campos traduzíveis conforme a matriz canônica da PEA-0023, cálculo determinístico de `hash_origem` (16 hex chars do SHA-256 UTF-8 sobre texto bruto pré-`aplicar_tabela_nas_imagens`), leitura/escrita fail-fast de sidecars `database/<croqui_id>/i18n/<locale>.yaml` (cabeçalho SPDX ODbL-1.0), validador estrito de integridade de links/imagens Markdown, compilação para `PacoteTraducaoCroqui` (aplicando `aplicar_tabela_nas_imagens` nos mesmos campos Markdown em que `compilar_croqui` aplica) e diagnóstico unificado de pendências.
- **Migração `0010` e ciclo de vida contínuo de UIDs**: cria `migracoes/0010_idioma_original_e_uids_traducao.py` (`MIGRATION_ID = 10`, `AFETA_VERSAO_SERVING = False`), aplica-a na base `database/` e estende geração, ordenação (`uid` como 1ª chave), indexação, saneamento e auditoria às 4 entidades (`Patrocinador`, `Estacionamento`, `TrechoNavegacao`, `MarcoNavegacao`) em `navegacao_controller.py`, `deduplicador_gpx.py`, `croqui_model.py`, `indice_uids_model.py`, `gerenciar_uids_lib.py`, `preparar_submissao_lib.py` e `tests/contrato_database_uids_test.py`.
- **Pipeline de compilação, serving, PR preview e corte limpo de `ResumoCroqui`**:
  - Em `scripts/deploy_generated.py`, `scripts/preparar_submissao_lib.py` e `scripts/calcular_tamanho_croqui_lib.py`: compila sidecars `i18n/<locale>.yaml` para `traducoes/<locale>.binarypb` em `arquivos_externos` / `arquivos_serving.yaml`, contabiliza `pasta_anexos` e `pasta_traducoes` em `tamanho_download_bytes` (inclusive no fallback de preservados), valida SPDX `ODbL-1.0` e ausência de extensões vazadas também em `i18n/*.yaml`, propaga `db_dir` em `passo_c_gerar_indice` e reporta erros ao Sentry.
  - Em `serving/diff_croqui_pr_lib.py` e `serving/renderizador_resumo_pr_lib.py`: separa `traducoes/*.binarypb` de `DiffImagem` para jamais renderizar tags `<img>` quebradas nos resumos de PR.
  - **BREAKING (corte limpo sincronizado com `aresta_api#34`)**: remove preenchimento de `ResumoCroqui.resumo` e `ResumoCroqui.descricao` em `deploy_generated.py`, remove `sintetizar_retrocompatibilidade_resumo_v4` em `preparar_submissao_lib.py` e atualiza os testes de contrato em `tests/` (bloqueando referências futuras via AST).
- **Painel de Qualidade e Saúde (`editor/core/avaliador_nota_qualidade.py`, `editor/views/widget_painel_qualidade.py`, `scripts/medir_saude_croquis.py`)**: adiciona a tarefa proporcional não-bloqueante `etapa2_traducoes_croqui` (`100` pontos máximos, elevando `nota_maxima` de `8980` para `9080`), lida em memória no `CroquiModel` sem I/O na UI thread (Princípio IX), com ação rápida `page:traducoes` e inclusão em `COLUNAS_TAREFAS_PAINEL` / `STATUS_CROQUIS.md`.
- **Buffer transacional no `CroquiModel`, Undo/Redo (`ComandoEditor`), Aba `page:traducoes` e MCP**:
  - Mantém sidecars `i18n/` em buffer de memória no `CroquiModel` (carregado em background por `carregador_croqui.py` e persistido somente em `extrair_arquivos_e_serializar`, preservando 100% o fluxo **Descartar alterações** e o `GerenciadorDiario`).
  - `ComandoSalvarTraducao` e `ComandoSalvarLoteTraducoes` herdam de `ComandoEditor`, implementam `serializar`/`deserializar` registrados em `deserializar_comando` e emitem `traducoes_alteradas`.
  - Aba lazy-loaded `PaginaTraducoes` (`page:traducoes`, índice `7`) + `WidgetEditorTraducoes` (seletor dos 8 idiomas-alvo, filtros, editor lado a lado com preview Markdown único) + `ComboBoxSemScroll` para `Croqui.idioma_original` na aba Dados + introspecção MCP (`_obter_widget_alvo_mcp`, `_obter_selecao_mcp`, `aresta_focar_elemento`, `_recarregar_dados_apos_salvamento`).
  - Ferramentas MCP `aresta_listar_traducoes_pendentes` e `aresta_salvar_traducoes_croqui` em `editor/mcp/ferramentas_traducao.py` registradas no catálogo unificado.

## Capabilities

### New Capabilities
- `traducoes-croquis`: Infraestrutura ponta a ponta de tradução offline-first de croquis no `aresta_db` (migração `0010` + ciclo de vida de UIDs, sidecars `i18n/<locale>.yaml`, compilação validada em `traducoes/<locale>.binarypb`, diff/prévia de PR sem quebrar imagens, limpeza de `ResumoCroqui`, tarefa `etapa2_traducoes_croqui` de 100 pts, buffer transacional + `ComandoEditor` + aba `page:traducoes` e ferramentas MCP).

### Modified Capabilities
<!-- Nenhuma spec existente requer modificação direta além do registro da nova capacidade coesa `traducoes-croquis`. -->

## Impact

- **Submódulo**: `aresta_api` (ponteiro para `4312dfb`, PR `aresta-climb/aresta_api#34`).
- **Novos módulos (com testes 1:1 e 100% cobertura)**: `editor/core/traducoes_croqui.py`, `migracoes/0010_idioma_original_e_uids_traducao.py`, `editor/commands/comandos_traducao.py`, `editor/views/widget_editor_traducoes.py`, `editor/mcp/ferramentas_traducao.py`.
- **Módulos atualizados**: `editor/models/croqui_model.py`, `editor/models/indice_uids_model.py`, `editor/core/carregador_croqui.py`, `editor/core/avaliador_nota_qualidade.py`, `editor/commands/comandos_protobuf.py`, `editor/controllers/navegacao_controller.py`, `geoespacial/deduplicador_gpx.py`, `editor/views/estilo.py`, `editor/views/protobuf_widget_factory.py`, `editor/views/widget_painel_qualidade.py`, `editor/legacy_views/area_principal.py`, `editor/mcp/registro_ferramentas.py`, `editor/mcp/ferramentas_ciclo_vida.py`, `scripts/gerenciar_uids_lib.py`, `scripts/preparar_submissao_lib.py`, `scripts/deploy_generated.py`, `scripts/calcular_tamanho_croqui_lib.py`, `scripts/medir_saude_croquis.py`, `serving/diff_croqui_pr_lib.py`, `serving/renderizador_resumo_pr_lib.py`, `database/*/croqui.yaml`, `database/*/mapa_navegacao.yaml`, testes de contrato em `tests/` e `README.md`.
