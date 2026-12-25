# Design

## Context

Veja `proposal.md` para motivação e escopo geral. Esta é a **PR 1 de 2** da frente de estabilização e promoção da aba `page:traducoes` (coberta pela `PEA-0023`). A PR 1 corrige todos os bloqueadores de produção restantes (#2 a #5), reformula a ergonomia e performance do `WidgetEditorTraducoes` e corrige um aviso YAML em `openspec/config.yaml`. A PR 2 (`promover-aba-traducoes-editor`) fará o corte limpo da flag `--habilitar-traducoes` e adicionará cobertura dedicada no Robô Caótico e no Smoke Test pós-build.

Restrições arquiteturais vigentes (`AGENTS.md` e `editor/arquitetura_mvc_test.py`):
- Zero I/O de disco na thread principal Qt (orçamento `< 8 ms` por frame).
- Zero uso direto de `QMessageBox` fora de `editor/views/dialogos_mensagem.py` (usar `confirmar_acao` / `BotaoPadrao`).
- Zero chamadas a métodos/atributos privados do `CroquiModel` fora de `editor/models/` e `editor/commands/`.
- Toda mutação de estado via `ComandoEditor` serializável no `GerenciadorDiario`.

## Goals / Non-Goals

**Goals:**
- Garantir criação, edição, troca de `idioma_original`, salvamento assíncrono em background e recompilação experimental 100% livres de falhas ou vazamento de recursos.
- Integrar a edição de traduções ao mesmo padrão fluido de debounce + `mergeWith` + `GlobalUndoRedoFilter` + `FiltroSessaoFoco` já adotado na aba Dados, eliminando o botão manual `"Salvar tradução"`.
- Trazer diagnóstico e atualização da aba `page:traducoes` para dentro do orçamento de meio frame em croquis grandes (~500 campos), validando de forma determinística e anti-flaky.
- Cobertura comportamental de 100% em todos os módulos alterados e teste E2E completo da jornada real de produção.

**Non-Goals:**
- Remover a flag `--habilitar-traducoes` (`FlagsExperimentais.traducoes`) — escopo da PR 2.
- Adicionar ações de tradução ao Robô Caótico (`editor/caos/`) e cenários ao Smoke Test pós-build (`smoke_test_pacote.py`) — escopo da PR 2, logo após a promoção definitiva da aba.
- Alterar contratos Protobuf ou OpenAPI em `aresta_api`.

## Decisions

### 1. Diagnóstico incremental por idioma e cache de `campos_originais`
- **Decisão**: Adicionar `ResumoIdiomaTraducao`, `diagnosticar_idioma_traducoes(campos_originais, sidecar, idioma)` e `resumir_progresso_idiomas(campos_originais, traducoes_em_memoria, idiomas_alvo)` em `editor/core/traducoes_croqui.py`, além de `obter_traducoes_conflitantes_idioma_original(novo_idioma_original, traducoes_em_memoria)`.
- **Por quê**: Em croquis com ~509 campos, `diagnosticar_traducoes_croqui` constrói 4.072 instâncias de `ItemDiagnosticoTraducao` e re-projeta toda a árvore Protobuf (~9,15 ms antes mesmo de criar widgets Qt). Separando a extração de `campos_originais` (cacheada no `WidgetEditorTraducoes` e invalidada apenas por sinais de mutação do Protobuf) do diagnóstico de um único idioma ativo + contagem leve de inteiros nos 8 idiomas, a troca de idioma/filtro/busca e cada edição de tradução fazem 0 re-extrações da árvore Protobuf e constroem apenas os itens do idioma ativo (ou atualizam a linha editada *in-place*).
- **Alternativa rejeitada**: Rodar `diagnosticar_traducoes_croqui` em `QThread` separada. Adicionaria complexidade de sincronização/corrida de estado com `ReadOnlyProxy` e não resolveria a reconstrução completa do `QListWidget` a cada digitação.

### 2. Persistência de `i18n/*.yaml` estritamente em background via `ContextoMemoriaDeploy`
- **Decisão**:
  - Estender `CroquiModel.extrair_arquivos_e_serializar(..., traducoes_out: dict[str, Any] | None = None)`. Quando `persistir_no_disco=False`, zero I/O de disco é feito para `i18n/`; `traducoes_out` recebe `{"salvar": dict[str, SidecarTraducao], "remover": set[str]}` com os sidecars modificados e idiomas removidos.
  - Adicionar `CroquiModel.confirmar_traducoes_persistidas(salvos, removidos)` (limpando `_traducoes_modificadas` somente quando a instância em memória ainda coincide com o snapshot salvo, e `_traducoes_removidas` somente se o idioma continuar ausente) e `CroquiModel.obter_caminho_db_atual() -> Path | None` (expondo o diretório do croqui sem violar encapsulamento).
  - Estender `ContextoMemoriaDeploy`, `usar_contexto_memoria_deploy` e `TarefaSalvamento` com `traducoes_salvar` e `traducoes_remover`, mais a função idempotente `persistir_traducoes_contexto_memoria_no_disco(croqui_dir, contexto)`.
  - Em `passo_a_compilar_croquis` (`scripts/deploy_generated.py`), chamar `persistir_traducoes_contexto_memoria_no_disco` imediatamente **antes** de `corrigir_database` (e portanto já **após** qualquer `git mv` de renomeação executado em `processar_renomeacao_e_compilacao`), e chamá-la também dentro de `persistir_contexto_memoria_no_disco` para cobrir o caminho de fallback caso a compilação falhe antes do Passo A.
- **Por quê**: Elimina 100% do I/O de `i18n/` na UI thread, evita conflito falso em `podar_traducoes_orfas_disco` após troca de `idioma_original`, preserva compatibilidade total com renomeação de ID (`git mv`) e protege edições concorrentes feitas enquanto o worker de salvamento roda.

### 3. Fluxo de `idioma_original` novo, ausente e troca reversível
- **Decisão**:
  - `GerenciadorCroquiExperimental.criar_novo_croqui` grava `"idioma_original": IDIOMA_ORIGINAL_PADRAO` (`"pt-BR"`).
  - `ProtobufWidgetFactory.create_widget` mantém os 9 itens oficiais em `ComboBoxSemScroll` e define `setPlaceholderText("Não informado")`; `WidgetFormularioProtobuf` define `currentIndex(-1)` quando `not has_val` para `Croqui.idioma_original`.
  - `CmdAlterarCampo.__init__` detecta `self.modalidade == "primitivo"`, `self.campo_nome == "idioma_original"`, `caminho_msg is None`, `traducoes_removidas_memoria is None` e `valor_novo` preenchido, populando `self.traducoes_removidas_memoria` via `obter_traducoes_conflitantes_idioma_original(...)`. O mecanismo existente de `_remover_traducoes_em_memoria` / `_restaurar_traducoes_em_memoria` e serialização no diário trata `redo()`, `undo()` e anonimização automaticamente (cobrindo tanto GUI quanto MCP).
  - Em `WidgetFormularioProtobuf`, antes de chamar `self.controller.alterar_primitivo` para `Croqui.idioma_original`, verifica se existem traduções conflitantes em `self.model.obter_traducoes_em_memoria()` e pede confirmação via `confirmar_acao(...)`; em caso de recusa, restaura o índice anterior com sinais bloqueados.

### 4. Edição fluida em `WidgetEditorTraducoes` sem botão "Salvar tradução"
- **Decisão**:
  - Remover `btn_salvar`; adicionar `btn_aprovar_revisao` ("Aprovar revisão humana"), `campo_busca` (`QLineEdit` com `setClearButtonEnabled(True)`), e `btn_proximo_pendente` ("Próximo pendente", atalho `Alt+Down` / `F3`).
  - Desabilitar undo interno do Qt no editor de tradução (`editor_traducao.setUndoRedoEnabled(False)`), instalar `_garantir_filtro_undo_redo`, `_garantir_filtro_sessao_foco` e usar `TemporizadorCoalescencia(atraso_padrao_ms=250)`.
  - Estender `ComandoSalvarTraducao` com `ID_COMANDO = 1009`, `pode_mesclar: bool = False`, `session_id: int | str | None = None`, `id()` e `mergeWith()` (mesclando apenas comandos consecutivos com mesmos `(idioma, uid, campo, session_id)` e ambos com `pode_mesclar=True`).
  - Aprovação humana e limpeza usam `pode_mesclar=False` para manter ações discretas e reversíveis isoladamente no histórico.
  - Validação Markdown roda em tempo real: rascunhos com links/imagens quebrados exibem `label_erro_validacao` sem enviar comando ao histórico; se o usuário tentar trocar de item, idioma ou filtro com rascunho inválido pendente, `confirmar_acao` pergunta se deseja descartar o rascunho inválido ou continuar editando.
  - `forcar_consolidacao_pendente()` descarrega imediatamente o temporizador em `JanelaPrincipal._forcar_consolidacao_dados_pendente()` (acionado por `Ctrl+S`, `Ctrl+Z`, `Ctrl+Y` e `closeEvent()`) e antes de sair da aba em `_trocar_pagina()`.
  - Direção RTL aplicada em `editor_traducao` e `preview_markdown` (`setLayoutDirection` + `document().defaultTextOption().setTextDirection`), com `preview_markdown.document().setBaseUrl(QUrl.fromLocalFile(str(caminho_db) + "/"))` quando `model.obter_caminho_db_atual()` existe.

```mermaid
flowchart TD
    A["Digitação em editor_traducao"] --> B["Validação Markdown em tempo real"]
    B -->|Inválido| C["Exibe erro inline sem mutar modelo"]
    B -->|Válido| D["Agenda TemporizadorCoalescencia (250ms)"]
    D --> E["ComandoSalvarTraducao (pode_mesclar=True, session_id)"]
    E --> F["CroquiModel (buffer RAM) + GerenciadorDiario"]
    G["Ctrl+S / Ctrl+Z / Troca de aba / closeEvent"] --> H["forcar_consolidacao_pendente()"]
    H --> E
    F --> I["TarefaSalvamento (background QThread)"]
    I --> J["persistir_traducoes_contexto_memoria_no_disco -> corrigir_database -> sincronizar_traducoes_exportaveis"]
    J --> K["JanelaPrincipal._on_salvar_sucesso -> confirmar_traducoes_persistidas()"]
```

## Matriz de Integração Transversal

| Ponto de Integração | Como esta mudança se integra | Verificação planejada |
|---|---|---|
| **Criação do zero** (`GerenciadorCroquiExperimental.criar_novo_croqui`) | Grava `idioma_original: pt-BR` no `croqui.yaml` inicial e compila normalmente. | Teste unitário em `croqui_experimental_test.py` + teste de jornada E2E. |
| **Carregamento** (`carregador_croqui.py` / `CroquiModel.carregar_arquivos_externos`) | Continua carregando `i18n/*.yaml` em background; `CroquiModel.obter_caminho_db_atual()` alimenta `baseUrl` do preview Markdown. | Teste em `croqui_model_test.py` e `widget_editor_traducoes_test.py`. |
| **Edição** (`WidgetEditorTraducoes`, `WidgetFormularioProtobuf`, `ComandoSalvarTraducao`, `CmdAlterarCampo`) | Digitação com debounce + `mergeWith` no histórico; aprovação humana discreta; troca de `idioma_original` confirma e poda sidecar conflitante de forma reversível (GUI e MCP). | Testes comportamentais em `comandos_traducao_test.py`, `comandos_protobuf_test.py`, `widget_editor_dados_test.py`, `widget_editor_traducoes_test.py`. |
| **Exclusão / Renomeação** (`CmdRemoverRepeated`, `LocalRepoWorkspace` / `ExperimentalWorkspace`) | Poda de traduções órfãs da PR #180 preservada; em renomeação de ID (`git mv`), `persistir_traducoes_contexto_memoria_no_disco` grava já no diretório final renomeado dentro de `passo_a_compilar_croquis`. | Testes em `deploy_generated_test.py` e `worker_test.py`. |
| **Persistência em background** (`extrair_arquivos_e_serializar`, `TarefaSalvamento`, `ContextoMemoriaDeploy`) | Zero I/O de `i18n/` na UI thread quando `persistir_no_disco=False`; persistência e remoção ocorrem na `QThread` de salvamento, com limpeza de flags dirty somente após confirmação em `_on_salvar_sucesso`. | Testes em `croqui_model_test.py`, `deploy_generated_test.py`, `worker_test.py` e E2E. |
| **Recompilação experimental** (`GerenciadorCroquiExperimental.compilar_croqui`) | Move `traducoes` para `pasta_previa` no pré-build, preserva `traducoes` na compactação pós-build e remove `compilado/traducoes/` quando não houver mais pacotes compilados. | Teste unitário em `croqui_experimental_test.py` + teste E2E com 2 recompilações. |
| **Descarte (`Discard`)** (`JanelaPrincipal.closeEvent`) | Como `i18n/` nunca é gravado durante edição, fechar escolhendo `Discard` mantém `i18n/` intacto no disco. | Validado via `comandos_traducao_test.py` e `croqui_model_test.py`. |
| **Recuperação de diário** (`GerenciadorDiario`, `deserializar_comando`) | `ComandoSalvarTraducao` (com `pode_mesclar`/`session_id`) e `CmdAlterarCampo` (com `traducoes_removidas_memoria`) serializam, anonimizam e deserializam integralmente. | Testes em `comandos_traducao_test.py` e `comandos_protobuf_test.py`. |
| **Teardown / Encerramento** (`PaginaTraducoes.encerrar_recursos`, `JanelaPrincipal._encerrar_recursos_janela`, `closeEvent`) | `closeEvent` consolida digitação pendente antes de checar `isClean()`; `_encerrar_recursos_janela` chama `pagina_traducoes.encerrar_recursos()`, parando o temporizador e desconectando todos os sinais do modelo. | Teste em `area_principal_test.py` e jornada E2E. |
| **UX / Atalhos globais** (`Ctrl+S`, `Ctrl+Z`, `Ctrl+Y`, `Alt+Down`/`F3`, `ar` RTL) | `GlobalUndoRedoFilter` + `setUndoRedoEnabled(False)` delegam `Ctrl+Z`/`Ctrl+Y` à pilha global; `forcar_consolidacao_pendente` roda em `Ctrl+S`/`Ctrl+Z`/`Ctrl+Y`/troca de aba; `ar` ativa RTL em editor e preview. | Testes em `widget_editor_traducoes_test.py` e `area_principal_test.py`. |
| **Robô Caótico** (`editor/caos/`) | **Programado explicitamente para a PR 2 (`promover-aba-traducoes-editor`)**, quando a aba deixa de depender de `--habilitar-traducoes` e passa a estar ativa no ciclo padrão do editor. | Verificado na PR 2. |
| **Smoke Test pós-build** (`editor/release_tools/smoke_test_pacote.py`) | **Programado explicitamente para a PR 2 (`promover-aba-traducoes-editor`)**, junto à promoção da aba para o executável padrão sem flag experimental. | Verificado na PR 2. |

## Risks / Trade-offs

- **Risco: Edição concorrente durante `TarefaSalvamento` em background** → Mitigação: `extrair_arquivos_e_serializar` captura referências imutáveis (`SidecarTraducao` é `@dataclass(frozen=True)`) e `confirmar_traducoes_persistidas` só limpa `_traducoes_modificadas[loc]` se `self._traducoes_em_memoria.get(loc) is sidecar_salvo`.
- **Risco: Reentrância de sinais ao atualizar a linha editada *in-place* em `WidgetEditorTraducoes`** → Mitigação: guardar flag `_atualizando_ui` durante a atualização de texto/rótulos da lista e preservar a posição do cursor na caixa de texto quando a mutação originou-se da própria digitação local (re-sincronizando o texto do editor apenas em Undo/Redo ou mutação externa como MCP).
- **Risco: Flakiness em validação de performance no CI** → Mitigação: o teste de escala usa uma fixture sintética determinística fixa de ~500 campos e verifica invariantes estruturais determinísticas (0 I/O de disco, 0 re-extrações de `campos_originais` em edições/filtros/busca e diagnóstico restrito ao idioma ativo), sem depender de limites rígidos de wall-clock no runner do CI.
- **Risco: Violações de guarda AST (`editor/arquitetura_mvc_test.py`)** → Mitigação: todo diálogo modal usa `confirmar_acao` de `dialogos_mensagem.py`, `WidgetEditorTraducoes` usa `model.obter_caminho_db_atual()` (método público), e `editor/arquitetura_mvc_test.py` roda obrigatoriamente na validação da PR.
