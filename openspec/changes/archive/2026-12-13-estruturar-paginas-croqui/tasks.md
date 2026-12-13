# Tasks

## 1. Schema Protobuf Estruturado e Stubs (`aresta_api`)

- [x] 1.1 Atualizar `aresta_api/src/proto_validacao_test.py` (Red) e adicionar `PaginaTexto` (`uid`, `titulo`, `subtitulo`, `conteudo: ArquivoMarkdown`) e `PaginasCroqui` (`capa: ArquivoMarkdown`, `regras`, `explorar`, `comunidade`) em `aresta_api/proto/croqui.proto`, conectar `PaginasCroqui paginas = 33` em `Croqui`, marcar `Croqui.botoes = 14`, `Botao` e `DestinoBotao` como `deprecated = true` e `INVISIVEL`, regenerar bindings com `uv run python aresta_api/build.py` e verificar com `uv run pytest aresta_api/`.
- [x] 1.2 Atualizar `tests/esquema_proto_test.py` para validar `Croqui.paginas`, `PaginasCroqui`, `PaginaTexto` (incluindo `uid` invisível e `titulo_na_ui = true`) e a deprecação/invisibilidade de `Croqui.botoes`, `Botao` e `DestinoBotao`, verificando com `uv run pytest tests/esquema_proto_test.py`.

## 2. Migração `0008` Idempotente de Botões para Páginas

- [x] 2.1 Escrever `migracoes/0008_estruturar_paginas_croqui_test.py` (Red) e implementar `migracoes/0008_estruturar_paginas_croqui.py` (`AFETA_VERSAO_SERVING = False`, `MIGRATION_ID = 8`) aplicando a classificação revisada (`capa.md`/título Capa → `paginas.capa`, regras/avisos/ética/conduta/segurança → `paginas.regras`, comunidade/créditos/hospedagem/comércio/contatos/telefones úteis → `paginas.comunidade`, demais → `paginas.explorar`), preservando `uid`s e caminhos `.md`, removendo `botoes` e gravando `ultima_migracao: 8`, verificando 100% de cobertura com `uv run pytest --cov=migracoes/0008_estruturar_paginas_croqui.py migracoes/0008_estruturar_paginas_croqui_test.py`.

## 3. Pipeline de Compilação Dual-Write `v4`, Catálogo SQLite e Serving

- [x] 3.1 Atualizar `scripts/preparar_submissao_lib_test.py` (Red) e refatorar `scripts/preparar_submissao_lib.py` para auditar UIDs, corrigir referências/markdown e expandir arquivos diretamente sobre `Croqui.paginas` (`capa`, `regras`, `explorar`, `comunidade`), executando `sintetizar_retrocompatibilidade_paginas_v4` no instante final de `compilar_croqui()` antes de `sintetizar_retrocompatibilidade_pico_v4` e da gravação de `compilado.binarypb` e `compilado.yaml`, verificando com `uv run pytest scripts/preparar_submissao_lib_test.py`.
- [x] 3.2 Atualizar os testes `*_test.py` em `scripts/` (Red) e refatorar `scripts/gerar_catalogo_sqlite_lib.py`, `scripts/gerenciar_uids_lib.py`, `scripts/verificar_binarypb.py` e `scripts/deploy_generated_test.py` para operarem sobre `Croqui.paginas`, verificando com `uv run pytest scripts/` e confirmando `get_db_version() == "v4"`.
- [x] 3.3 Atualizar os testes `*_test.py` em `serving/` (Red) e refatorar `serving/agente_feedback/avaliador_impacto_feedback.py` e `serving/agente_feedback/localizador_arquivos_croqui.py` para inspecionarem `Croqui.paginas`, verificando com `uv run pytest serving/`.

## 4. Editor Desktop, Servidor MCP e Hillclimb de Qualidade

- [x] 4.1 Atualizar testes em `editor/models/`, `editor/commands/` e `editor/core/` (Red) e refatorar `croqui_model.py` (`CAMPOS_REPEATED_COM_UID_INDEXADO` com `regras`, `explorar`, `comunidade`), `indice_uids_model.py`, `carregador_croqui.py`, `migracao_setor.py` e `contexto.py` para suportarem `PaginasCroqui` e `PaginaTexto` (incluindo hidratação/salvamento de `paginas.capa` e das listas de `PaginaTexto`), verificando com `uv run pytest editor/models/ editor/commands/ editor/core/carregador_croqui_test.py editor/core/migracao_setor_test.py tests/contrato_editor_serializacao_test.py`.
- [x] 4.2 Atualizar testes em `editor/views/`, `editor/legacy_views/`, `editor/controllers/` e `editor/caos/` (Red) e adaptar `tree_view_adapter.py` (exibindo `paginas` na raiz de `Croqui` e evitando nó redundante para `ArquivoMarkdown`), `widget_editor_dados.py`, `area_principal.py` e `fabrica_dataset_caos.py` para o modelo `PaginasCroqui`, verificando com `uv run pytest editor/views/ editor/legacy_views/ editor/controllers/ editor/caos/`.
- [x] 4.3 Atualizar `editor/core/avaliador_nota_qualidade_test.py` (Red) e evoluir `editor/core/avaliador_nota_qualidade.py` para avaliar `etapa1_instrucoes_acesso` sobre `paginas.explorar`, adicionar `etapa2_pagina_regras` (`100` pts sobre `paginas.regras`), `etapa3_capa_explorar` (`10` pts sobre `paginas.capa`) e `etapa3_paginas_comunidade` (`10` pts sobre `paginas.comunidade`) referenciando `aresta_criar_pagina_croqui`, verificando com `uv run pytest editor/core/avaliador_nota_qualidade_test.py editor/views/widget_painel_qualidade_test.py`.
- [x] 4.4 Atualizar testes em `editor/mcp/` (Red), adicionar a ferramenta `aresta_criar_pagina_croqui` em `editor/mcp/ferramentas_comandos.py`, impor rejeição *fail-fast* de qualquer `uid` enviado pelo agente em criações de entidades com `uid` (`aresta_adicionar_repeated` e `aresta_criar_pagina_croqui`), atualizar `aresta_particionar_pdf_croqui` em `editor/mcp/ferramentas_ciclo_vida.py` para `PaginasCroqui`, atualizar `docs/mcp.md`, `docs/catalogo_sqlite_e_delta_sync.md` e skills em `.agents/skills/`, verificando com `uv run pytest editor/mcp/`.

## 5. Contratos AST/v4, Migração da Base e Verificação Integrada

- [x] 5.1 Criar `tests/contrato_retrocompatibilidade_paginas_v4_test.py` (validando o dual-write `v4` de `paginas` para `botoes` em `compilado.binarypb` e `compilado.yaml`) e estender `tests/contrato_campos_deprecados_protobuf_test.py` para bloquear via AST usos de `.botoes`, `Botao`, `DestinoBotao` e atribuição `['botoes']` fora de `sintetizar_retrocompatibilidade_paginas_v4`, atualizando `tests/contrato_database_uids_test.py` e `tests/contrato_retrocompatibilidade_pico_v4_test.py`, verificando com `uv run pytest tests/`.
- [x] 5.2 Aplicar a migração `0008` e executar `uv run python scripts/deploy_generated.py` sobre todos os 43 croquis de `database/`, verificando que nenhum `database/*/croqui.yaml` contém a chave `botoes`, que todos os 181 itens foram migrados conforme a tabela revisada preservando UIDs e que `generated/` foi recompilado sem erros.
- [x] 5.3 Executar `uv run ruff check .`, `uv run mypy .` e `uv run pytest` completos para garantir 100% de aprovação, tipagem estrita e conformidade com `AGENTS.md`.

## Workflow follow-up

- Sincronizar delta specs com `openspec/specs/` e arquivar `estruturar-paginas-croqui` via `/openspec-archive-change`.
- Realizar commit, push, abertura de PR e merge em `aresta_api` e `aresta_db`.
