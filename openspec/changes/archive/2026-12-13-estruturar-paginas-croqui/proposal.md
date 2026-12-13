# Proposal

## Why

Atualmente a abstração de `Croqui.botoes` é uma lista plana desacoplada da organização real apresentada no aplicativo Aresta (`Regras`, `Setores & Escaladas`, `Explorar` e `Comunidade`), forçando o aplicativo a decidir paginação por heurísticas frágeis baseadas em palavras-chave no texto do botão. Donos de croquis relatam que não é óbvio onde cada botão aparecerá no app, títulos são sobrescritos e textos acabam classificados na seção errada; estruturar explicitamente as páginas do croqui no `croqui.proto` elimina a heurística no app e torna o Editor um espelho fiel da experiência do escalador.

> **Dispensa de PEA:** autorizada explicitamente pelo mantenedor porque o processo de PEAs em `aresta_api/peas/` ainda não entrou em atividade operacional.

## What Changes

- **Schema Protobuf (`aresta_api/proto/croqui.proto`)**:
  - Introduz as mensagens `PaginaTexto` (`uid`, `titulo`, `subtitulo`, `conteudo: ArquivoMarkdown`) e `PaginasCroqui` (`capa: ArquivoMarkdown`, `regras`, `explorar`, `comunidade`), conectada à raiz de `Croqui` no campo `paginas = 33`.
  - Marca `Croqui.botoes = 14`, `Botao` e `DestinoBotao` com `deprecated = true` e `INVISIVEL` na UI, preservando-os exclusivamente para dual-write *non-breaking* no endpoint `v4`.
- **Migração `0008_estruturar_paginas_croqui.py` e Base de Dados (`database/`)**:
  - Migra de forma determinística e idempotente (`AFETA_VERSAO_SERVING = False`) os 181 botões existentes nos 43 croquis de `database/` para `paginas.capa`, `paginas.regras`, `paginas.explorar` e `paginas.comunidade` conforme classificação revisada, preservando integralmente todos os `uid`s NanoID das páginas.
- **Compilação Dual-Write `v4`, Catálogo SQLite e Serving**:
  - Atualiza `compilar_croqui()` para expandir e validar `Croqui.paginas` (incluindo `capa` e as três coleções `regras`/`explorar`/`comunidade`) e sintetizar o campo legado `botoes` no instante final antes da gravação de `compilado.binarypb` e `compilado.yaml` (paridade 1:1 sem *breaking change* `v4`).
  - Atualiza `gerar_catalogo_sqlite_lib.py`, `gerenciar_uids_lib.py`, `verificar_binarypb.py` e `serving/agente_feedback/` para operarem exclusivamente sobre `Croqui.paginas`.
- **Editor Desktop, Servidor MCP e Hillclimb de Qualidade**:
  - Adapta `CroquiModel`, `IndiceUidsModel`, `carregador_croqui`, `migracao_setor`, `ProtobufTreeViewAdapter`, `WidgetEditorDados` e `fabrica_dataset_caos` para o novo sub-proto `PaginasCroqui` (exibindo `"Páginas do Croqui"` com `Capa`, `Regras`, `Explorar` e `Comunidade` na árvore).
  - Adiciona a ferramenta MCP ergonômica `aresta_criar_pagina_croqui` e endurece **qualquer** criação de entidade com `uid` via MCP (`aresta_adicionar_repeated` e `aresta_criar_pagina_croqui`) para rejeitar *fail-fast* qualquer `uid` fornecido pelo agente, gerando sempre via `gerar_uid()` (CSPRNG) e retornando o `uid` gerado + caminho na árvore.
  - Evolui o motor Hillclimb (`avaliador_nota_qualidade.py`) com critérios claros para páginas canônicas (`Como chegar`/acesso em `explorar`, `Regras` em `regras`, `Apresentação/Capa` em `capa`/`explorar` e `Créditos`/comunidade em `comunidade`).
  - Atualiza `aresta_particionar_pdf_croqui`, `docs/mcp.md`, skills em `.agents/skills/` e testes de contrato (AST e descritor `v4`).

## Capabilities

### New Capabilities
- `paginas-estruturadas-croqui`: Modelo estruturado `PaginasCroqui` (`capa`, `regras`, `explorar`, `comunidade`) e `PaginaTexto` em `croqui.proto`, migração idempotente `0008` dos croquis, compilação `v4` *non-breaking* com dual-write para `Croqui.botoes` e blindagem de contrato via AST e descritores.

### Modified Capabilities
- `editor-controle-mcp`: Inclusão da ferramenta `aresta_criar_pagina_croqui`, suporte de `aresta_particionar_pdf_croqui` a `PaginasCroqui` e rejeição *fail-fast* de `uid` enviado pelo agente em qualquer criação de entidade com `uid` via MCP, retornando sempre `uid` gerado via CSPRNG + caminho na árvore.
- `painel-nota-qualidade-croqui`: Evolução dos critérios de qualidade no motor Hillclimb para pontuar páginas canônicas estruturadas em `Croqui.paginas` (`Regras`, `Como chegar`/acesso em `Explorar`, `Capa`/apresentação e páginas de `Comunidade`/créditos) com ações rápidas diretas para as respectivas seções no Editor.

## Impact

- **Submódulo `aresta_api`**: `proto/croqui.proto`, bindings gerados (`proto/generated/`), `src/proto_validacao_test.py`.
- **Migrações e Compilador**: `migracoes/0008_estruturar_paginas_croqui.py`, `scripts/preparar_submissao_lib.py`, `scripts/gerar_catalogo_sqlite_lib.py`, `scripts/gerenciar_uids_lib.py`, `scripts/verificar_binarypb.py`, `scripts/deploy_generated.py`.
- **Editor Desktop e MCP**: `editor/models/croqui_model.py`, `editor/models/indice_uids_model.py`, `editor/core/carregador_croqui.py`, `editor/core/migracao_setor.py`, `editor/core/avaliador_nota_qualidade.py`, `editor/views/tree_view_adapter.py`, `editor/views/widget_editor_dados.py`, `editor/mcp/ferramentas_comandos.py`, `editor/mcp/ferramentas_ciclo_vida.py`, `editor/caos/fabrica_dataset_caos.py`.
- **Serving, Testes, Docs e Base**: `serving/agente_feedback/`, `tests/esquema_proto_test.py`, `tests/contrato_campos_deprecados_protobuf_test.py`, `tests/contrato_retrocompatibilidade_paginas_v4_test.py`, `docs/mcp.md`, `.agents/skills/`, 43 croquis em `database/` e artefatos em `generated/`.
- **Fora de escopo desta change (Fase 2 em `../aresta_app`)**: consumo direto de `Croqui.paginas` no app Flutter (hub `Regras → Setores → Explorar → Comunidade`, abertura direta para 1 item em `Regras`/`Comunidade` e remoção de `categorizacao_pico.dart`, `RegrasBottomSheet` e `TextCarouselNode`).
