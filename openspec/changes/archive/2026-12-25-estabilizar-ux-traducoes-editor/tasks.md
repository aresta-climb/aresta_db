# Tasks

## 1. Núcleo de Traduções e Comandos de Histórico (TDD)

- [x] 1.1 Adicionar `ResumoIdiomaTraducao`, `diagnosticar_idioma_traducoes`, `resumir_progresso_idiomas` e `obter_traducoes_conflitantes_idioma_original` em `editor/core/traducoes_croqui.py` com testes TDD em `editor/core/traducoes_croqui_test.py` atingindo 100% de cobertura comportamental.
- [x] 1.2 Adicionar `ID_COMANDO = 1009`, `pode_mesclar`, `session_id`, `id()` e `mergeWith()` em `ComandoSalvarTraducao` (`editor/commands/comandos_traducao.py`) e validar mesclagem, Undo/Redo, serialização/anonimização e deserialização em `editor/commands/comandos_traducao_test.py` com 100% de cobertura.
- [x] 1.3 Estender `CmdAlterarCampo` (`editor/commands/comandos_protobuf.py`) para capturar e podar reversivelmente o sidecar conflitante quando `Croqui.idioma_original` for alterado para um idioma já traduzido em memória, verificando Undo/Redo e recuperação de diário em `editor/commands/comandos_protobuf_test.py`.

## 2. Croqui Experimental e Persistência Assíncrona de `i18n/` (TDD)

- [x] 2.1 Gravar `idioma_original: pt-BR` em `GerenciadorCroquiExperimental.criar_novo_croqui` e incluir `"traducoes"` na descompactação, compactação e limpeza de `compilado/traducoes/` em `GerenciadorCroquiExperimental.compilar_croqui` (`editor/core/croqui_experimental.py`), validando em `editor/core/croqui_experimental_test.py` com 100% de cobertura.
- [x] 2.2 Eliminar I/O de `i18n/` na thread principal em `CroquiModel.extrair_arquivos_e_serializar(..., persistir_no_disco=False, traducoes_out=...)` e adicionar `confirmar_traducoes_persistidas` e `obter_caminho_db_atual` em `editor/models/croqui_model.py`, verificando em `editor/models/croqui_model_test.py`.
- [x] 2.3 Integrar snapshot de traduções (`traducoes_salvar` e `traducoes_remover`) em `ContextoMemoriaDeploy`, `usar_contexto_memoria_deploy`, `persistir_traducoes_contexto_memoria_no_disco`, `persistir_contexto_memoria_no_disco`, `passo_a_compilar_croquis` (`scripts/deploy_generated.py`) e `TarefaSalvamento` (`editor/core/worker.py`), verificando persistência em background, renomeação e fallback de erro em `scripts/deploy_generated_test.py` e `editor/core/worker_test.py`.

## 3. Seletor de `idioma_original` e Reforma de UX/Performance da Aba Traduções (TDD)

- [x] 3.1 Configurar placeholder `"Não informado"` no seletor de `Croqui.idioma_original` (`editor/views/protobuf_widget_factory.py` e `editor/views/widget_editor_dados.py`) e exigir confirmação via `confirmar_acao` quando houver traduções conflitantes (restaurando índice anterior ao cancelar), verificando em `editor/views/protobuf_widget_factory_test.py` e `editor/views/widget_editor_dados_test.py`.
- [x] 3.2 Reformular `WidgetEditorTraducoes` (`editor/views/widget_editor_traducoes.py`): remover botão `"Salvar tradução"`, integrar debounce (`TemporizadorCoalescencia`), `GlobalUndoRedoFilter`, `FiltroSessaoFoco`, `forcar_consolidacao_pendente`, confirmação de descarte de rascunho Markdown inválido, botão `"Aprovar revisão humana"`, busca (`campo_busca`), `"Próximo pendente"` (`Alt+Down`/`F3`), progresso por idioma no combo, exibição de `origem_anterior`, RTL no `preview_markdown` com `baseUrl` local e cache de `campos_originais` com atualização incremental, verificando 100% de cobertura em `editor/views/widget_editor_traducoes_test.py`.
- [x] 3.3 Integrar `PaginaTraducoes.forcar_consolidacao_pendente()`, `PaginaTraducoes.encerrar_recursos()`, consolidação em `_forcar_consolidacao_dados_pendente()` / `_trocar_pagina()` / `closeEvent()` e passagem/confirmação de `traducoes_out` em `JanelaPrincipal` (`editor/legacy_views/area_principal.py`), verificando em `editor/legacy_views/area_principal_test.py`.

## 4. Jornada Ponta a Ponta, Escala Anti-Flaky e Qualidade Global

- [x] 4.1 Implementar teste de jornada ponta a ponta real (`criar_novo_croqui` -> `JanelaPrincipal` com `--habilitar-traducoes` -> edição com debounce -> salvamento assíncrono em background sem I/O na UI -> `compilado/traducoes/*.binarypb` -> remoção de idioma e 2ª recompilação limpando `.binarypb` -> troca de `idioma_original` com confirmação + Undo/Redo -> teardown) em `editor/legacy_views/area_principal_test.py`.
- [x] 4.2 Implementar teste determinístico anti-flaky em fixture sintética fixa de ~500 campos em `editor/views/widget_editor_traducoes_test.py` verificando 0 I/O de disco, 0 re-extrações de `campos_originais` em edições/filtros/busca e diagnóstico restrito ao idioma ativo. (Integração ao Robô Caótico e Smoke Test pós-build estão agendadas explicitamente na PR 2 `promover-aba-traducoes-editor`, conforme `design.md`.)
- [x] 4.3 Executar cobertura de 100% nos módulos alterados, `editor/arquitetura_mvc_test.py`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy editor scripts serving` e `uv run python scripts/validador_cabecalhos.py` com zero falhas.

## Workflow follow-up

- Sincronizar delta specs para `openspec/specs/traducoes-croquis/spec.md`, validar com `openspec validate --specs` e arquivar a mudança em `openspec/changes/archive/`.
- Criar commit assinado (`git commit -s`), fazer push da branch `feat/estabilizar-ux-traducoes-editor`, abrir PR 1 no GitHub, aguardar CI 100% verde e realizar merge.
