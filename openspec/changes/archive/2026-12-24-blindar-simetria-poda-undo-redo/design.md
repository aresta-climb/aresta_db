# Design

## Context

Veja `proposal.md` para a motivação e a investigação forense da Issue #161 (`ARESTA-EDITOR-1N`, seed `400837422`).
No estado atual (`HEAD` pós `dad286b2` e `56e4044b`), a poda de submensagens singulares vazias está confinada a `CmdAlterarCampo._podar_submensagens_vazias` e só é invocada para as modalidades `primitivo`, `submensagem` e `oneof`. Além disso:
- `CroquiModel._alterar_metadados_caminho_novo` sempre atribui `msg.Extensions[ext_descriptor].caminho_novo = valor_novo`, mantendo a extensão materializada mesmo ao voltar para `""`;
- `CmdAdicionarRepeated.undo()` e `CmdRemoverRepeated.executar_redo()` não invocam poda após esvaziar a última lista `repeated` de uma submensagem sem `uid` (como `SecaoPaginas`);
- `WidgetCampoNomeArquivo` em `WidgetFormularioPadrao` armazena `protobuf_msg_id` fixo no momento da criação, perdendo sincronização reativa no `Redo` caso `ArquivoMarkdown` seja podado e recriado;
- `WidgetEditorMarkdown._consolidar_edicao` envia `""` em vez de `None` ao limpar o campo.

## Goals / Non-Goals

**Goals:**
- Garantir simetria determinística binária (`SerializeToString(deterministic=True)`) em ciclos `Do -> Undo -> Redo` para extensões `ext_metadados_arquivo`, `CmdAdicionarRepeated` e `CmdRemoverRepeated` sobre submensagens singulares inicialmente ausentes.
- Unificar o algoritmo de poda de submensagens vazias em `ComandoEditor._podar_submensagens_vazias`, sem duplicação entre classes de comando.
- Manter `WidgetCampoNomeArquivo` e `WidgetEditorMarkdown` sincronizados visualmente após poda multi-nível (`ArquivoMarkdown` → `SecaoPaginas` → `PaginasCroqui`).
- Evitar comandos espúrios e variantes `oneof` com string vazia ao apagar conteúdo em `WidgetEditorMarkdown`.

**Non-Goals:**
- Alterar contratos `.proto` em `aresta_api/` ou formato de persistência no disco (`croqui.yaml` / `.md`).
- Alterar a semântica de mensagens que possuem `uid` preenchido (como `Setor`, `Grupo`, `Escalada`, `PaginaTexto`): nelas `ListFields()` nunca fica vazio porque `uid` continua populado, logo a poda nunca remove entidades com identidade própria.
- Modificar a suíte de receitas legadas já aprovadas em `editor/caos/caminhos_regressao/`.

## Decisions

### 1. Promover `_podar_submensagens_vazias` para `ComandoEditor`
- **Escolha:** Mover `_podar_submensagens_vazias(self, msg: Any) -> None` de `CmdAlterarCampo` para `ComandoEditor` e invocá-la em:
  1. `CmdAlterarCampo._aplicar_mutacao` (incluindo `modalidade == "extensao"`);
  2. `CmdAdicionarRepeated.undo()`;
  3. `CmdRemoverRepeated.executar_redo()`.
- **Racional:** Evita duplicação de lógica de subida na árvore Protobuf (`caminho_msg` → `navegar_para_alvo` → `ClearField` + `dado_alterado.emit`). Como a condição de parada verifica `not msg_atual.ListFields()` e `field_pai.containing_oneof is None`, a poda é intrinsecamente segura: nunca remove mensagens com `uid` ou outros campos preenchidos nem variantes de `oneof`.
- **Alternativa descartada:** Executar poda dentro de `CroquiModel._remover_repeated` ou `_alterar_metadados_caminho_novo`. Descartada porque `CroquiModel` recebe apenas `msg` (sem `caminho_msg`), exigindo varredura DFS `O(Croqui)` a cada mutação; na camada de `ComandoEditor`, `self._caminho_msg` já está disponível em `O(profundidade)`.

### 2. Limpeza de `caminho_novo` e `ClearExtension` condicional em `CroquiModel._alterar_metadados_caminho_novo`
- **Escolha:** Quando `valor_novo` for `None` ou `""`:
  - Se `msg.HasExtension(ext_descriptor)`: executar `ext.ClearField("caminho_novo")` e, se `not ext.ListFields()`, executar `msg.ClearExtension(ext_descriptor)`.
  - Caso contrário (valor não vazio): atribuir `msg.Extensions[ext_descriptor].caminho_novo = valor_novo`.
  - Sempre emitir `self.dado_alterado.emit(msg, ext_descriptor.name)` ao final.
- **Racional:** Se `caminho_original` ou `dados_json_originais` estiverem preenchidos na extensão (caso de arquivo já existente em disco), `ext.ListFields()` permanece não vazio e a extensão é preservada intacta. Se `caminho_novo` era o único campo (caso de submensagem recém-criada em memória), `ClearExtension` zera `msg.ListFields()`, permitindo que `_podar_submensagens_vazias` restaure o estado binário exato anterior.
- **Compatibilidade com comandos legados:** `CmdAlterarMetadadosCaminhoNovo` em `comandos_legados.py` delega ao mesmo método `_alterar_metadados_caminho_novo`, herdando a limpeza segura sem quebrar contratos de leitura (`msg.Extensions[ext].caminho_novo` continua retornando `""` quando acessado, mas `HasExtension` fica `False` quando vazia).

### 3. Revinculação de `WidgetCampoNomeArquivo` por caminho canônico
- **Escolha:** Em `WidgetFormularioPadrao._render_filename_field`, quando `caminho_alvo_wrapper` for não vazio (caso de `ArquivoMarkdown`), registrar `widget_nome.setProperty("protobuf_caminho_alvo", caminho_alvo_wrapper)`. Adicionar método `revincular_campos_nome_arquivo()` em `WidgetFormularioPadrao`, acionado por `WidgetEditorDados._on_dado_alterado` quando `campo_nome in ("paginas", "regras", "explorar", "comunidade", "conteudo")`: ele navega via `_navegar_alvo_no_modelo`, atualiza `protobuf_msg_id` em `widget_nome` e `widget_nome.edit_nome`, e sincroniza o texto exibido se a extensão tiver sido limpa.
- **Racional:** Espelha exatamente o mecanismo já validado para `WidgetEditorMarkdown` e `SecaoPaginas` no PR #165, sem recriar o formulário nem perder foco do usuário.

### 4. Normalização `"" -> None` em `WidgetEditorMarkdown._consolidar_edicao`
- **Escolha:** Converter `valor_novo = text if text != "" else None` antes de comparar `if val_antigo != valor_novo:` e invocar `self.controller.alterar_primitivo(...)`.
- **Racional:** Para campos primitivos (`descricao`), `CroquiModel._set_primitivo` já trata `""` e `None` identicamente via `ClearField`; para campos `oneof` (`ArquivoMarkdown.conteudo`), enviar `None` faz `CmdAlterarCampo` limpar a variante `oneof` e podar a submensagem `ArquivoMarkdown` vazia, além de impedir a criação de comando espúrio quando o campo começa ausente (`val_antigo is None`) e termina vazio (`text == ""`).

## Risks / Trade-offs

- **Risco:** Testes existentes de `ext_metadados_arquivo` que acessem `msg.Extensions[ext].caminho_novo` após `undo()` esperando `""` (como `comandos_protobuf_test.py:1252`).
  → **Mitigação:** Em Protobuf Python, ler `msg.Extensions[ext].caminho_novo` após `ClearExtension` continua retornando `""` (valor padrão), porém não ativa a extensão apenas por leitura escalar. Ainda assim, executaremos toda a suíte para confirmar zero regressões e verificar `HasExtension` explicitamente nos novos testes.
- **Risco:** Poda em `CmdRemoverRepeated.executar_redo()` quando o último item de `SecaoPaginas.subpaginas` for removido durante drag-and-drop de migração entre seções (como o teste `test_migracao_paginas_drag_drop`).
  → **Mitigação:** `WidgetEditorDados._on_dado_alterado` já dispara `revincular_secoes_paginas()` para `campo_nome in ("paginas", "regras", "explorar", "comunidade")`, mantendo `tree_model`, `cached_forms` e `card_containers` consistentes. Validaremos especificamente o teste de migração e toda a suíte `widget_editor_dados_test.py`.
