# Proposal

## Why

A investigação forense da Issue #161 (`ARESTA-EDITOR-1N`, seed `400837422` do Robô Caótico) confirmou que a quebra original de simetria `Undo/Redo` em `ArquivoMarkdown.conteudo` já foi corrigida nos commits `dad286b2` (PR #160, `editor-v0.7.0`) e `56e4044b` (PR #165, `editor-v0.7.1`), mas revelou brechas residuais reais na mesma classe de simetria determinística binária no código atual:

1. **`CmdAlterarCampo` na modalidade `extensao` (`ext_metadados_arquivo`)**: desfazer a definição de `caminho_novo` em um `ArquivoMarkdown` inicialmente ausente (ex.: `croqui.paginas.regras.conteudo`) grava `""` sem limpar o campo/extensão nem podar as submensagens ancestrais vazias (`conteudo`, `regras`, `paginas`), quebrando o hash determinístico do Protobuf no `Undo`.
2. **`CmdAdicionarRepeated.undo()` e `CmdRemoverRepeated.executar_redo()`**: remover o único item de uma lista `repeated` pertencente a uma submensagem singular sem `uid` inicialmente ausente (ex.: `croqui.paginas.regras.subpaginas`) não poda os ancestrais vazios (`regras`, `paginas`), quebrando a simetria binária no `Undo`.
3. **Revinculação de `WidgetCampoNomeArquivo` após poda**: quando `ArquivoMarkdown` é podado no `Undo`, o widget de nome de arquivo mantinha o `protobuf_msg_id` obsoleto, deixando de atualizar o texto visual em um `Redo` subsequente.
4. **Limpeza de texto Markdown para vazio (`""`)**: `WidgetEditorMarkdown._consolidar_edicao` enviava `""` em vez de `None`, mantendo a variante `oneof` ativa com string vazia (`conteudo=""`) e permitindo comandos espúrios quando `val_antigo is None`.

**Governança PEA (Dispensa Técnica):** Conforme o Princípio XI do `AGENTS.md`, esta mudança dispensa PEA por se tratar exclusivamente de bugfix técnico de integridade/simetria de `Undo/Redo` e atualização da especificação existente, sem introduzir nova funcionalidade de produto nem alterar contratos de `aresta_api`.

## What Changes

- Promover `_podar_submensagens_vazias` para `ComandoEditor` em `editor/commands/comandos_protobuf.py` e aplicá-la de forma consistente após:
  - `CmdAlterarCampo` nas modalidades `primitivo`, `submensagem`, `oneof` e `extensao`;
  - `CmdAdicionarRepeated.undo()` e `CmdRemoverRepeated.executar_redo()`.
- Ajustar `CroquiModel._alterar_metadados_caminho_novo` em `editor/models/croqui_model.py` para executar `ClearField("caminho_novo")` quando `valor_novo` for `""` ou `None` e `ClearExtension(ext_descriptor)` se a extensão ficar vazia (`not ext.ListFields()`), preservando outros campos como `caminho_original` e `dados_json_originais`.
- Atualizar `WidgetFormularioPadrao` e `WidgetEditorDados` em `editor/views/widget_editor_dados.py` para revincular `WidgetCampoNomeArquivo` via caminho canônico quando `ArquivoMarkdown` ou seções de `PaginasCroqui` forem podados, e normalizar `text == ""` para `None` em `WidgetEditorMarkdown._consolidar_edicao`.
- Adicionar testes unitários e comportamentais espelhados (1:1, sem mocks internos) cobrindo todos os fluxos de simetria binária `Undo/Redo` e revinculação da UI para evitar regressões.
- Sincronizar a especificação `undo-redo-protobuf` contemplando a poda em cascata em `oneof`, `extensao` e `repeated`, além da revinculação multi-nível de componentes de formulário.

## Capabilities

### New Capabilities
*(Nenhuma nova capacidade de produto; apenas endurecimento de invariantes existentes.)*

### Modified Capabilities
- `undo-redo-protobuf`: Estender os requisitos de poda em cascata de submensagens singulares vazias (incluindo `oneof`, `ext_metadados_arquivo` e listas `repeated` em containers sem `uid`) e de revinculação viva de widgets de formulário após `ClearField` no pai.

## Impact

- **Model (`editor/models/croqui_model.py` e `croqui_model_test.py`)**: limpeza limpa de `caminho_novo` e `ClearExtension` quando `ext_metadados_arquivo` ficar vazia.
- **Commands (`editor/commands/comandos_protobuf.py` e `comandos_protobuf_test.py`)**: promoção de `_podar_submensagens_vazias` para `ComandoEditor` e uso em `CmdAlterarCampo` (`extensao`), `CmdAdicionarRepeated.undo()` e `CmdRemoverRepeated.executar_redo()`.
- **Views (`editor/views/widget_editor_dados.py` e `widget_editor_dados_test.py`)**: revinculação de `WidgetCampoNomeArquivo` após poda e normalização de limpeza de texto vazio em `WidgetEditorMarkdown`.
- **Specs (`openspec/specs/undo-redo-protobuf/spec.md`)**: atualização dos requisitos e cenários de simetria `Undo/Redo` e resolução/revinculação pós-poda.
