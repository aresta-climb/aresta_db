# Tasks: Seções Simétricas de Páginas e UX da Árvore de Dados

## 1. Migração 0009, Compilador, Catálogo e Serving
- [x] 1.1 Criar `migracoes/0009_estruturar_secoes_paginas.py` (`AFETA_VERSAO_SERVING = False`, `MIGRATION_ID = 9`) e `migracoes/0009_estruturar_secoes_paginas_test.py` (TDD, 100% cobertura) migrando `capa` → `explorar.conteudo`, itens únicos de `regras`/`comunidade` → `conteudo` base, e demais páginas → `subpaginas`.
- [x] 1.2 Executar a migração `0009` sobre todos os croquis em `database/` verificando contagens e preservação integral dos arquivos `.md`.
- [x] 1.3 Atualizar `scripts/preparar_submissao_lib.py`, `scripts/gerenciar_uids_lib.py`, `scripts/gerar_catalogo_sqlite_lib.py`, `scripts/verificar_binarypb.py`, `serving/agente_feedback/` e seus respectivos testes para `SecaoPaginas` e dual-write `v4` completo.
- [x] 1.4 Atualizar testes de contrato (`tests/contrato_*_test.py`, `tests/esquema_proto_test.py`) e recompilar toda a base `generated/` + `STATUS_CROQUIS.md` (`deploy_generated.py --force`).

## 2. Modelos, Comandos, Controllers e Carregamento do Editor
- [x] 2.1 Atualizar `editor/commands/comandos_protobuf.py` e testes para suportar resolução de submensagens lazy em `PaginasCroqui` e `SecaoPaginas` (mesmo antes de `HasField`).
- [x] 2.2 Atualizar `editor/models/croqui_model.py`, `editor/models/indice_uids_model.py`, `editor/core/carregador_croqui.py`, `editor/caos/fabrica_dataset_caos.py` e respectivos testes para serializar, hidratar e indexar `SecaoPaginas.{conteudo,subpaginas}`.
- [x] 2.3 Implementar `CroquiController.migrar_pagina` (e atualizar `editor/core/migracao_setor.py`) com testes unitários e de integração (Undo/Redo preservando `uid` e metadados de arquivo).

## 3. UX da Árvore de Dados e Formulários do Editor
- [x] 3.1 Adicionar ícones temáticos de árvore em `editor/views/estilo.py` e testes em `editor/views/estilo_test.py`.
- [x] 3.2 Refatorar `editor/views/tree_view_adapter.py` e `tree_view_adapter_test.py`: suporte a `MensagemFormatoUi.TRANSPARENTE`, filhos diretos de `SecaoPaginas` sem expando intermediário, `DecorationRole`/`ForegroundRole`/`FontRole`, contadores `(N)` inline, expandos puros sem `ItemIsSelectable` e flags de drag-and-drop para `SecaoPaginas`/`PaginaTexto`.
- [x] 3.3 Refatorar `editor/views/widget_editor_dados.py` e `widget_editor_dados_test.py`: ignorar campos `TRANSPARENTE` no formulário pai, nota explicativa contextual em `SecaoPaginas`, alternância de expansão no clique simples em expandos puros sem limpar formulário, menu de contexto/adição direta em `SecaoPaginas`, foco por URI seguro para expandos puros e drag-and-drop de `PaginaTexto` intra e inter-seções via `migrar_pagina`.

## 4. Motor de Qualidade, MCP, Docs e Skills
- [x] 4.1 Atualizar `editor/core/avaliador_nota_qualidade.py`, `scripts/medir_saude_croquis.py` e testes para avaliar `conteudo` ou `subpaginas` e emitir URIs de foco para `node:regras`, `node:explorar` e `node:comunidade`.
- [x] 4.2 Atualizar `editor/mcp/ferramentas_comandos.py` (`aresta_criar_pagina_croqui` com `secao` + `destino: "subpagina" | "conteudo_base"`), `ferramentas_ciclo_vida.py`, `ferramentas_conhecimento.py` e todos os testes MCP.
- [x] 4.3 Atualizar `docs/mcp.md`, `.agents/skills/` e testes de integração/E2E (`editor/legacy_views/`, `editor/views/widget_painel_qualidade_test.py`, etc.).

## 5. Verificação Final e Arquivamento
- [x] 5.1 Executar `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` e a suíte completa `uv run pytest` com 100% de cobertura comportamental nos módulos tocados.
- [x] 5.2 Sincronizar delta specs em `openspec/specs/`, validar rigorosamente com `openspec validate --strict` e arquivar a mudança OpenSpec.
