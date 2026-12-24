# Tasks

## 1. Limpeza de Extensão `ext_metadados_arquivo` no `CroquiModel`

- [x] 1.1 Escrever testes comportamentais em `editor/models/croqui_model_test.py` cobrindo limpeza de `caminho_novo` vazio/`None` (executando `ClearField` + `ClearExtension` quando vazia) e preservação de `caminho_original` quando presente, confirmar falha inicial (Red), implementar o ajuste em `CroquiModel._alterar_metadados_caminho_novo` em `editor/models/croqui_model.py` e validar aprovação via `uv run pytest editor/models/croqui_model_test.py`

## 2. Poda Unificada de Submensagens Vazias em `ComandoEditor`

- [x] 2.1 Escrever testes comportamentais de simetria binária (`SerializeToString(deterministic=True)`) em `editor/commands/comandos_protobuf_test.py` cobrindo `CmdAlterarCampo` na modalidade `extensao` (`ext_metadados_arquivo` em `SecaoPaginas.conteudo` ausente, incluindo preservação de `caminho_original` irmão), `CmdAdicionarRepeated.undo()` em `croqui.paginas.regras.subpaginas` ausente e `CmdRemoverRepeated.executar_redo()` removendo a última subpágina de `SecaoPaginas`, confirmar falha inicial (Red), promover `_podar_submensagens_vazias` para `ComandoEditor` e invocá-la nos três caminhos em `editor/commands/comandos_protobuf.py`, validando via `uv run pytest editor/commands/comandos_protobuf_test.py`

## 3. Revinculação de `WidgetCampoNomeArquivo` e Normalização de Markdown Vazio

- [x] 3.1 Escrever testes comportamentais Qt em `editor/views/widget_editor_dados_test.py` cobrindo: (a) ciclo completo editar nome do arquivo `.md` em `SecaoPaginas` inicialmente ausente → `Undo` (poda multi-nível) → `Redo` (atualização visual de `WidgetCampoNomeArquivo`) → novo `Undo` → nova edição sem erro; (b) limpeza de texto em `WidgetEditorMarkdown` para `""` podando `ArquivoMarkdown` com `Undo/Redo` simétrico e sem empilhar comando espúrio quando o campo já estava ausente; confirmar falha inicial (Red), implementar `revincular_campos_nome_arquivo()` e a normalização `"" -> None` em `editor/views/widget_editor_dados.py`, validando via `uv run pytest editor/views/widget_editor_dados_test.py`

## 4. Verificação Integrada, Regressão e Qualidade

- [x] 4.1 Executar a suíte de regressão do Robô Caótico (`uv run pytest editor/caos/regressao_caminhos_test.py`), os testes afetados de `editor/models/`, `editor/commands/` e `editor/views/`, além de `uv run ruff check .`, `uv run ruff format --check .` e `uv run mypy editor coleta_de_betas`, confirmando 100% de aprovação sem regressões

## Workflow follow-up

- Sincronizar delta specs em `openspec/specs/undo-redo-protobuf/spec.md`, validar com `openspec validate --specs` e arquivar a mudança `blindar-simetria-poda-undo-redo`.
- Assinar commit com DCO (`git commit -s`), publicar branch, abrir Pull Request referenciando `Fixes #161`, aguardar CI, realizar merge na `main` e confirmar o fechamento da Issue #161.
