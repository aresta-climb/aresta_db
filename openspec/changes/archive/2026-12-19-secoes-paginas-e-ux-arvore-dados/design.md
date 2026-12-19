# Design: Seções Simétricas de Páginas e UX da Árvore de Dados

## Context

Com `SecaoPaginas` e `MensagemFormatoUi.TRANSPARENTE` publicados no `aresta_api`, o Editor Aresta precisa refletir fielmente a estrutura de 3 seções do aplicativo (`Regras`, `Explorar`, `Comunidade`) diretamente na raiz da árvore de `Croqui`, eliminando ruído estrutural e distinguindo visual e comportamentalmente entidades editáveis, expandos puros e ações virtuais de criação.

## Goals / Non-Goals

**Goals:**
- Achatar `PaginasCroqui` (`TRANSPARENTE`) na árvore e no formulário de `Croqui`, expondo `Regras`, `Explorar` e `Comunidade` diretamente sob `Croqui` (antes de `Setores ou grupos`).
- Permitir edição direta do conteúdo base (`SecaoPaginas.conteudo`) ao selecionar `Regras`, `Explorar` ou `Comunidade`, mantendo suas `subpaginas` como filhos diretos na árvore (sem expando intermediário `"Subpáginas"`).
- Diferenciar visualmente e comportamentalmente os 3 tipos de nós da árvore (editável, expando puro não selecionável com toggle no clique, e ação virtual `+ Adicionar ...`).
- Suportar arrastar e soltar `PaginaTexto` tanto para reordenar na mesma seção quanto para mover entre `Regras`, `Explorar` e `Comunidade` atomicamente via `QUndoStack` (`CmdMacro`), preservando `uid` e shadow state de arquivo `.md`.
- Migrar determinística e idempotentemente os 44 croquis via migração `0009` preservando dual-write `v4` *non-breaking*.

**Non-Goals:**
- Não alterar a versão de serving (`v4` permanece intacta).
- Não remover o dual-write `v4` de `Croqui.botoes` na compilação.
- Não alterar o formato físico dos arquivos `.md` de páginas durante a migração `0009` (apenas reorganizar referências no `croqui.yaml`).

## Decisions

### 1. Hierarquia da Árvore e Transparência (`TRANSPARENTE` + `campo_repeated_direto`)

```mermaid
flowchart TD
    C["Croqui (editável)"] --> R["Regras (SecaoPaginas editável)"]
    C --> E["Explorar (SecaoPaginas editável)"]
    C --> M["Comunidade (SecaoPaginas editável)"]
    C --> SG["Setores ou grupos (N) — expando puro, não selecionável"]
    R --> R0["PaginaTexto 0"]
    R --> RAdd["+ Adicionar Página"]
    E --> E0["PaginaTexto 0"]
    E --> EAdd["+ Adicionar Página"]
    M --> MAdd["+ Adicionar Página"]
    SG --> S0["Setor (editável)"]
    SG --> G0["Grupo (editável)"]
    SG --> SGAdd["+ Adicionar Setor ou Grupo"]
```

- **Por quê:** `MensagemFormatoUi.TRANSPARENTE = 8` é uma regra declarativa no `.proto`:
  - Em `ProtobufNode._is_descriptor_eligible`, `TRANSPARENTE` retorna `False`.
  - Em `ProtobufNode._is_descriptor_inline_or_leaf`, `TRANSPARENTE` retorna `False`, permitindo que `_collect_eligible_under_message` desça recursivamente e promova os filhos `SEPARADO` (`regras`, `explorar`, `comunidade`) para o nó pai (`Croqui`), mesmo antes de `HasField("paginas")` ou `HasField(secao)` ser `True`.
  - Em `WidgetFormularioPadrao._render_message_fields`, campos cujo tipo tem `MensagemFormatoUi.TRANSPARENTE` são ignorados no formulário pai (como `SEPARADO` e `ONEOF`).
- **Contêiner direto em `SecaoPaginas`:** Quando `ProtobufNode` representa uma `SecaoPaginas`, armazena `campo_repeated_direto = SecaoPaginas.DESCRIPTOR.fields_by_name["subpaginas"]`. Em `_populate_children()`, os itens de `subpaginas` e o nó virtual `+ Adicionar Página` são anexados diretamente sob o nó `SecaoPaginas`, sem nó expando `"Subpáginas"`.
- **Resolução de submensagens lazy em `comandos_protobuf.py`:** `resolver_alvo_mensagem` e `resolver_caminho_mensagem` descem por campos cujos tipos sejam `PaginasCroqui` ou `SecaoPaginas` mesmo quando `HasField` ainda é `False`, garantindo que o primeiro texto digitado em `Regras`/`Explorar`/`Comunidade` ou a primeira subpágina adicionada em um croqui novo nunca dispare falso erro de "mensagem órfã".

### 2. Taxonomia Visual e Interação na Árvore (`estilo.py`, `tree_view_adapter.py`, `widget_editor_dados.py`)

| Categoria de Nó | Ícone (`QtAwesome`) | Cor do Texto | Fonte / Rótulo | Flags / Clique |
| :--- | :--- | :--- | :--- | :--- |
| Entidade / Página Editável (`Croqui`, `Regras`, `Explorar`, `Comunidade`, `PaginaTexto`, `Grupo`, `Setor`, `Escalada`) | Temático (`mountain`, `shield-alt`, `compass`, `users`, `file-alt`, `layer-group`, `map-pin`, `route`) | `#212529` (padrão) | Normal; `SecaoPaginas` exibe `Nome (N)` quando `N > 0` | Selecionável (`ItemIsSelectable`); abre formulário à direita |
| Expando Puro (`Setores ou grupos`, `Setores`, `Escaladas`, etc.) | `fa5s.folder` (`#6e7781`) | `#57606a` (discreto) | Normal com contador `Nome (N)` | **Sem `ItemIsSelectable`** (`ItemIsEnabled \| ItemIsDropEnabled`); clique simples alterna `setExpanded` sem limpar o formulário aberto |
| Ação Virtual (`+ Adicionar ...`) | `fa5s.plus-circle` (`#2b579a`) | `#2b579a` (destaque) | Itálico | `ItemIsEnabled`; clique dispara criação imediata via histórico |

- **Navegação por URI de foco (`_on_foco_requisitado`):**
  - URIs das ações de qualidade passam a apontar diretamente para `page:dados/node:root/node:Croqui/node:regras`, `.../node:explorar` e `.../node:comunidade`.
  - Se uma URI apontar para um expando puro (`expando:...`), `_on_foco_requisitado` expande ancestrais e o próprio expando e faz `scrollTo`, sem tentar selecioná-lo nem apagar o formulário aberto.

### 3. Drag-and-Drop de `PaginaTexto` entre Seções (`migracao_setor.py`, `croqui_controller.py`, `widget_editor_dados.py`)

- `validar_movimento_permitido` autoriza `origem_tipo == "paginatexto"` sobre `destino_tipo == "secaopaginas"` (`eh_sobre_item == True`), entre `destino_tipo == "paginatexto"` (`eh_sobre_item == False`), e antes de `destino_tipo == "no_adicao"` com `campo_destino == "subpaginas"` (`eh_sobre_item == False`).
- `CroquiController.migrar_pagina(secao_origem, indice_origem, secao_destino, indice_destino)` executa em um único `CmdMacro`:
  1. `CmdRemoverRepeated` na `secao_origem.subpaginas[indice_origem]` (limpando `imagens_removidas_ram` para preservar imagens em RAM).
  2. `CmdAdicionarRepeated` na `secao_destino.subpaginas[idx_final]` com cópia fiel da `PaginaTexto` (incluindo `uid` e extensão `ArquivoMarkdown.ext_metadados_arquivo`).
  3. Reindexação de `IndiceUidsModel`, expansão do nó de destino e seleção da página na nova posição.

### 4. Migração `0009` e Síntese Dual-Write `v4`

- **Migração `0009_estruturar_secoes_paginas.py`:**
  - `AFETA_VERSAO_SERVING = False`, `MIGRATION_ID = 9`.
  - Detecta o formato anterior (onde `paginas` possui `capa` ou listas diretas em `regras`/`explorar`/`comunidade`) e converte para `SecaoPaginas` (`{conteudo, subpaginas}`):
    - `paginas.capa` → `paginas.explorar.conteudo`
    - `paginas.regras` com 1 item (com `conteudo` preenchido) → `paginas.regras.conteudo` (descartando a lista `subpaginas`); com ≥ 2 itens → `paginas.regras.subpaginas`
    - `paginas.comunidade` com 1 item (com `conteudo` preenchido) → `paginas.comunidade.conteudo`; com ≥ 2 itens → `paginas.comunidade.subpaginas`
    - `paginas.explorar` (qualquer quantidade) → `paginas.explorar.subpaginas`
  - Idempotente: se a seção já estiver no formato `dict` de `SecaoPaginas`, preserva intacta e grava `ultima_migracao: 9`.
- **Dual-Write `v4` (`sintetizar_retrocompatibilidade_paginas_v4`):**
  - Mantém total compatibilidade com versões anteriores do `aresta_app`:
    1. Se `explorar.conteudo` presente → sintetiza botão `"Capa"` (para que o app v4 antigo reconheça como capa inline).
    2. Se `regras.conteudo` presente → sintetiza botão `"Regras"`.
    3. Subpáginas de `regras` → botões preservando `uid` e `titulo`.
    4. Subpáginas de `explorar` → botões preservando `uid` e `titulo`.
    5. Se `comunidade.conteudo` presente → sintetiza botão `"Comunidade"`.
    6. Subpáginas de `comunidade` → botões preservando `uid` e `titulo`.

### 5. Motor de Qualidade e MCP

- **Motor de qualidade (`avaliador_nota_qualidade.py`):**
  - `etapa1_instrucoes_acesso`: satisfeita se `paginas.explorar.conteudo` OU qualquer item em `paginas.explorar.subpaginas` tiver texto Markdown não vazio; ação rápida aponta para `.../node:Croqui/node:explorar`.
  - `etapa2_pagina_regras`: satisfeita se `paginas.regras.conteudo` OU qualquer item em `paginas.regras.subpaginas` tiver texto Markdown não vazio; ação rápida aponta para `.../node:Croqui/node:regras`.
  - `etapa3_capa_explorar`: satisfeita se `paginas.explorar.conteudo` tiver texto Markdown não vazio; ação rápida aponta para `.../node:Croqui/node:explorar/campo:conteudo`.
  - `etapa3_paginas_comunidade`: satisfeita se `paginas.comunidade.conteudo` OU qualquer item em `paginas.comunidade.subpaginas` tiver texto Markdown não vazio; ação rápida aponta para `.../node:Croqui/node:comunidade`.
- **MCP (`aresta_criar_pagina_croqui`):**
  - `secao`: `"regras" | "explorar" | "comunidade"` (corte limpo, sem `"capa"`).
  - `destino`: `"subpagina"` (padrão) ou `"conteudo_base"`.
  - Para `"conteudo_base"`, define `paginas.<secao>.conteudo` com `nome_arquivo` sanitizado (padrão `f"{secao}.md"`), retornando `caminho: f"paginas.{secao}.conteudo"` e `uid: ""`.
  - Para `"subpagina"`, exige `titulo`, gera `uid` via `gerar_uid()`, insere em `paginas.<secao>.subpaginas` e retorna `uid`, `caminho: f"paginas.{secao}.subpaginas.{idx}"` e `arquivo`.
  - Rejeita `uid` enviado pelo chamador (*fail-fast*).

## Risks / Trade-offs

- **[Testes existentes que selecionavam expandos puros ou usavam `node:paginas/expando:...`]** → Todos os testes unitários e de integração afetados serão atualizados para o novo contrato (não selecionabilidade de expandos puros e caminhos `node:regras`/`node:explorar`/`node:comunidade`).
- **[Nome de arquivo padrão ao editar `SecaoPaginas.conteudo` no editor]** → Em `CroquiModel.para_dicionario_e_salvar_externos`, os conteúdos base sem `caminho_novo` explícito recebem nomes determinísticos `regras.md`, `explorar.md` (ou preserva `capa.md` quando já existente em `caminho_original`) e `comunidade.md`.
- **[Promoção de item solitário na migração `0009` remove o `uid` daquele `PaginaTexto` único]** → Comportamento explicitamente confirmado pelo mantenedor: o conteúdo vira a página base da seção (`regras.conteudo` / `comunidade.conteudo`), e no dual-write `v4` continua acessível como botão `"Regras"` / `"Comunidade"`.
