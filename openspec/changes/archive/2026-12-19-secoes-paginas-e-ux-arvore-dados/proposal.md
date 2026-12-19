# Proposal: Seções Simétricas de Páginas e Renovação de UX da Árvore de Dados

> **Governança PEA:** Dispensa explícita de PEA confirmada pelo mantenedor (processo formal de PEA ainda não ativado para esta evolução de páginas de croqui).

## Why

Após a introdução de `Croqui.paginas` (`capa`, `regras`, `explorar`, `comunidade`), o uso real no Editor Aresta evidenciou dois problemas de usabilidade e modelagem:

1. **Assimetria e confusão cognitiva na árvore de dados:** `PaginasCroqui` aparecia como um nó editável ("Páginas do Croqui") contendo apenas o campo `Capa (Explorar)`, enquanto seus filhos `Regras`, `Explorar` e `Comunidade` eram expandos vazios cujo clique limpava o formulário à direita. Não era intuitivo onde clicar para editar conteúdo versus o que era apenas um agrupador expansível.
2. **Falta de página base simétrica por seção:** Editores frequentemente querem uma única página direta para **Regras** (19 croquis da base) ou **Comunidade** (16 croquis da base) ou um conteúdo de apresentação no topo de **Explorar** (35 croquis com `capa.md`), sem precisar criar subpáginas redundantes apenas para exibir um texto base. Além disso, faltavam sinais visuais claros na árvore (ícones, cores e contadores por categoria de nó) e suporte a arrastar e soltar páginas entre seções (`Regras` ↔ `Explorar` ↔ `Comunidade`).

## What Changes

- **Submódulo `aresta_api` atualizado:** Incorpora `MensagemFormatoUi.TRANSPARENTE = 8`, `SecaoPaginas` (`conteudo` + `subpaginas`) e `PaginasCroqui` transparente (`regras = 5`, `explorar = 6`, `comunidade = 7`, tags `1..4` e `capa` reservados).
- **Migração idempotente `0009_estruturar_secoes_paginas.py` (`AFETA_VERSAO_SERVING = False`, `MIGRATION_ID = 9`):**
  - Promove `paginas.capa` para `paginas.explorar.conteudo`.
  - Promove seções `paginas.regras` e `paginas.comunidade` com exatamente 1 item para `conteudo` base da respectiva seção (`subpaginas` vazio), preservando todos os arquivos `.md` intactos.
  - Preserva listas multi-item de `regras`/`comunidade` e todas as páginas de `explorar` em `subpaginas` com seus `uid`s NanoID intactos.
  - Migra todos os 44 croquis em `database/` e recompila `generated/` mantendo **dual-write v4 non-breaking** (`Croqui.botoes` sintetizado a partir de `explorar.conteudo`, `regras.conteudo`, `comunidade.conteudo` e todas as `subpaginas`).
- **Renovação de UX da Árvore de Dados (`tree_view_adapter.py`, `widget_editor_dados.py`, `estilo.py`):**
  - `PaginasCroqui` (`TRANSPARENTE`) desaparece da árvore e do formulário de `Croqui`, promovendo `Regras`, `Explorar` e `Comunidade` diretamente sob `Croqui` (antes de `Setores ou grupos`).
  - Cada `SecaoPaginas` exibe suas `subpaginas` diretamente como filhos (sem nó intermediário `"Subpáginas"`) seguidas por `+ Adicionar Página`, e ao ser clicada abre o formulário com nota explicativa contextual, editor de `Conteúdo da Seção` e cartão de `Subpáginas`.
  - Três categorias visuais distintas via `QtAwesome`, cor e fonte: entidades/páginas editáveis (ícone temático, texto escuro `#212529`, contador `(N)` em `SecaoPaginas`), expandos puros (ícone pasta, texto cinza `#57606a`, contador `(N)`, **não selecionáveis** com clique simples alternando expandir/recolher sem limpar o formulário à direita) e ações virtuais `+ Adicionar ...` (ícone `+`, itálico azul `#2b579a`).
  - Arrastar e soltar (`drag-and-drop`) de `PaginaTexto` para reordenar dentro da mesma seção **e** mover entre `Regras`, `Explorar` e `Comunidade` atomicamente via `CmdMacro` (Undo/Redo), preservando `uid` e metadados de arquivo.
- **Motor de Qualidade, MCP, Catálogo, Serving e Documentação:**
  - `avaliador_nota_qualidade.py` aceita conteúdo base ou subpáginas em `etapa1_instrucoes_acesso`, `etapa2_pagina_regras` e `etapa3_paginas_comunidade`, avalia `etapa3_capa_explorar` em `paginas.explorar.conteudo` e direciona atalhos para os nós editáveis `node:regras`, `node:explorar` e `node:comunidade`.
  - `aresta_criar_pagina_croqui` passa a aceitar `secao ∈ {"regras", "explorar", "comunidade"}` e `destino ∈ {"subpagina", "conteudo_base"}` (padrão `"subpagina"`), rejeitando `uid` enviado pelo chamador (*fail-fast*).
  - Atualiza `gerenciar_uids_lib.py`, `gerar_catalogo_sqlite_lib.py`, `preparar_submissao_lib.py`, `verificar_binarypb.py`, `serving/agente_feedback/`, `editor/core/carregador_croqui.py`, `editor/models/`, `editor/commands/`, `editor/controllers/`, `editor/caos/`, documentação e skills.

## Capabilities

### New Capabilities

_(Nenhuma nova capability raiz; evolui quatro capabilities existentes.)_

### Modified Capabilities

- `paginas-estruturadas-croqui`: Evolui o contrato para `SecaoPaginas` simétrica (`conteudo` + `subpaginas`), `PaginasCroqui` transparente, migração `0009` com promoção de `capa` e itens solitários de `regras`/`comunidade`, e dual-write `v4` abrangendo conteúdos base e subpáginas.
- `editor-dados-arvore`: Introduz transparência `TRANSPARENTE`, filhos diretos de `SecaoPaginas` sem expando intermediário, diferenciação visual em 3 categorias (ícones `QtAwesome`, cores e contadores), expandos puros não selecionáveis com alternância de expansão no clique e drag-and-drop de `PaginaTexto` entre seções via Undo/Redo.
- `editor-controle-mcp`: Atualiza `aresta_criar_pagina_croqui` para o modelo simétrico (`secao` + `destino: "subpagina" | "conteudo_base"`) e `aresta_particionar_pdf_croqui` para alocar subpáginas em `paginas.<secao>.subpaginas`.
- `painel-nota-qualidade-croqui`: Avalia `conteudo` base ou `subpaginas` nas tarefas de acesso, regras e comunidade, avalia `paginas.explorar.conteudo` em `etapa3_capa_explorar` e aponta ações rápidas diretamente para os nós editáveis `node:regras`, `node:explorar` e `node:comunidade`.

## Impact

- **Submódulo:** `aresta_api` atualizado para commit pós-merge de PR #22 (`017cbdd`).
- **Dados e Compilados:** Todos os 44 croquis em `database/` migrados para `ultima_migracao: 9`; `generated/` e `STATUS_CROQUIS.md` recompilados em `v4` sem quebra para versões antigas do app.
- **Código Python:** `migracoes/0009_*`, `scripts/`, `editor/views/`, `editor/core/`, `editor/models/`, `editor/controllers/`, `editor/commands/`, `editor/mcp/`, `editor/caos/`, `serving/agente_feedback/`, `tests/`.
- **Documentação e Skills:** `docs/mcp.md`, `.agents/skills/` atualizados para refletir `SecaoPaginas` e a nova assinatura de `aresta_criar_pagina_croqui`.
