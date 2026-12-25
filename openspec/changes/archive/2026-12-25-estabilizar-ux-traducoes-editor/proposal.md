# Proposal

## Why

A aba de Traduções (`page:traducoes`, implementada sob a PEA-0023) ainda apresenta bloqueadores funcionais e lacunas de experiência que impedem habilitá-la com segurança para revisão manual no Editor Desktop: croquis novos criados pelo editor não declaram `idioma_original` e quebram ao salvar traduções; alterar `idioma_original` para um idioma que já possui traduções gera conflito na compilação; recompilações experimentais não preservam nem limpam `compilado/traducoes/`; o salvamento de `i18n/*.yaml` ainda executa I/O síncrono na thread da UI; e o `WidgetEditorTraducoes` depende de um botão manual "Salvar tradução" (sem integração fluida ao debounce/`mergeWith` do Undo/Redo), recalcula os 8 idiomas inteiros a cada interação (excedendo o orçamento de 8 ms em croquis grandes) e carece de busca, atalho para próximo pendente, aprovação humana de traduções de IA, exibição de `origem_anterior`, progresso por idioma e suporte RTL completo no preview Markdown.

Esta mudança (PR 1 de 2) estabiliza o fluxo de ponta a ponta, corrige os bloqueadores remanescentes, aprimora a UX e otimiza a performance da aba de Traduções mantendo o corte limpo da flag `--habilitar-traducoes`, a integração ao Robô Caótico e a cobertura no Smoke Test pós-build para a PR 2 (`promover-aba-traducoes-editor`), garantindo revisão enxuta e modular.

**Governança:** Esta mudança é coberta pela **`PEA-0023`** aprovada e integrada na `main` (`aresta_api/peas/PEA-0023-internacionalizacao-global-ui-e-croquis.md`), sem alterações de contrato em `aresta_api`, combinada com correções técnicas internas e melhorias de UX/performance no Aresta Editor.

## What Changes

- **Criação de croquis novos e seletor honesto de `idioma_original`**:
  - `GerenciadorCroquiExperimental.criar_novo_croqui` passa a gravar `idioma_original: pt-BR` (`IDIOMA_ORIGINAL_PADRAO`) em `database/croqui.yaml`.
  - O seletor de `Croqui.idioma_original` em `ProtobufWidgetFactory` e `WidgetFormularioProtobuf` exibe placeholder `"Não informado"` (`currentIndex(-1)`) quando o campo não está preenchido no Protobuf, em vez de simular visualmente `PT · Português`.
- **Troca segura e reversível de `idioma_original` com traduções conflitantes**:
  - Nova função pura `obter_traducoes_conflitantes_idioma_original` em `editor/core/traducoes_croqui.py`.
  - `CmdAlterarCampo` captura e poda reversivelmente o sidecar em memória conflitante quando `Croqui.idioma_original` é alterado para um idioma com traduções existentes (suportando Undo/Redo, diário e anonimização tanto via GUI quanto via MCP).
  - `WidgetFormularioProtobuf` exibe diálogo de confirmação via `confirmar_acao` (`editor/views/dialogos_mensagem.py`) antes de efetivar a troca quando houver traduções conflitantes, restaurando a seleção anterior em caso de cancelamento.
- **Preservação e limpeza de `compilado/traducoes/` em recompilações experimentais**:
  - `GerenciadorCroquiExperimental.compilar_croqui` inclui `"traducoes"` na descompactação pré-build, preserva a pasta na compactação pós-build e remove `compilado/traducoes/` obsoleta quando a nova compilação não gera pacotes de tradução.
- **Persistência de `i18n/*.yaml` 100% em background e encerramento limpo de recursos**:
  - `CroquiModel.extrair_arquivos_e_serializar(..., persistir_no_disco=False, traducoes_out=...)` deixa de realizar qualquer I/O de `i18n/` na thread principal e devolve o snapshot de sidecars a salvar/remover para `TarefaSalvamento` e `ContextoMemoriaDeploy`, com confirmação pós-salvamento via `CroquiModel.confirmar_traducoes_persistidas` e `CroquiModel.obter_caminho_db_atual()`.
  - `PaginaTraducoes.encerrar_recursos()` desconecta sinais e descarta timers pendentes no teardown da `JanelaPrincipal`.
- **Refatoração de UX, Undo/Redo nativo e otimização de performance em `WidgetEditorTraducoes`**:
  - **BREAKING (UI interna do widget)**: remoção do botão manual `"Salvar tradução"`; edições na caixa de tradução passam a consolidar automaticamente com debounce (`TemporizadorCoalescencia`), `GlobalUndoRedoFilter`, `FiltroSessaoFoco`, `ComandoSalvarTraducao.mergeWith` (`ID_COMANDO = 1009`) e descarga forçada ao trocar de item/idioma/aba, salvar (`Ctrl+S`), desfazer/refazer (`Ctrl+Z`/`Ctrl+Y`) ou fechar a janela (`closeEvent`).
  - Proteção de rascunho Markdown inválido: exibe erro inline em tempo real sem gravar estado corrompido no histórico e solicita confirmação via `confirmar_acao` antes de descartar rascunho inválido ao trocar de campo/idioma/filtro.
  - Adição do botão `"Aprovar revisão humana"` (promove entradas `ia` ou `desatualizada` válidas para `origem="humano"` sem mesclagem), campo de busca em tempo real, botão e atalho `"Próximo pendente"` (`Alt+Down` / `F3`), contadores de progresso por idioma no seletor de idioma, exibição de `origem_anterior` em traduções desatualizadas, direção RTL no `preview_markdown` (`ar`) e `baseUrl` apontando para o diretório do croqui.
  - Otimização de performance: adição de `ResumoIdiomaTraducao`, `diagnosticar_idioma_traducoes` e `resumir_progresso_idiomas` em `editor/core/traducoes_croqui.py`, cache de `campos_originais` invalidado apenas por mutações do Protobuf e atualização incremental da linha editada no `WidgetEditorTraducoes`.
- **Qualidade e manutenção de configuração OpenSpec**:
  - Correção da aspa escalar em `openspec/config.yaml` (`rules.tasks[2]`) que gerava aviso no parser YAML do `openspec`.
  - Testes ponta a ponta da jornada real de tradução/salvamento/recompilação e teste determinístico anti-flaky em fixture sintética fixa de ~500 campos.

## Capabilities

### New Capabilities

_(Nenhuma nova capability raiz; todo o comportamento integra a capability existente `traducoes-croquis`.)_

### Modified Capabilities

- `traducoes-croquis`: Estende os requisitos da aba `page:traducoes`, criação de croqui experimental, troca de `idioma_original`, compactação de `compilado/traducoes/` e persistência em background de `i18n/*.yaml`.

## Impact

- **Núcleo de traduções e compilação**: `editor/core/traducoes_croqui.py`, `editor/core/croqui_experimental.py`, `scripts/deploy_generated.py`, `editor/core/worker.py`.
- **Modelo e comandos de histórico**: `editor/models/croqui_model.py`, `editor/commands/comandos_traducao.py`, `editor/commands/comandos_protobuf.py`.
- **Interface gráfica do Editor**: `editor/views/protobuf_widget_factory.py`, `editor/views/widget_editor_dados.py`, `editor/views/widget_editor_traducoes.py`, `editor/legacy_views/area_principal.py`.
- **Configuração OpenSpec**: `openspec/config.yaml`.
- **Testes**: arquivos `*_test.py` espelhados 1:1 para todos os módulos modificados, incluindo teste de jornada E2E real e validação de escala determinística em fixture sintética fixa.
- **Fora de escopo desta PR (tratado na PR 2 `promover-aba-traducoes-editor`)**: remoção da flag `--habilitar-traducoes`, integração ao Robô Caótico (`editor/caos/`) e cobertura no Smoke Test pós-build (`editor/release_tools/smoke_test_pacote.py`).
