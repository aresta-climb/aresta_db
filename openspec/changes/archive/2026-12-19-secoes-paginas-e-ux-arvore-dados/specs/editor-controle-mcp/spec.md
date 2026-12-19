## MODIFIED Requirements

### Requirement: Ativação na Tela de Seleção, Gestão de Croquis e Guarda sem Croqui Aberto
O servidor MCP primário MUST iniciar na `TelaDeCarregamento` e permanecer ativo na mesma porta durante toda a sessão (sem `processEvents`), expondo `aresta_listar_croquis`, `aresta_abrir_croqui_existente`, `aresta_importar_croqui_oficial`, `aresta_criar_novo_croqui` e `aresta_particionar_pdf_croqui` (pré-alocando esqueletos em `paginas.<secao>.subpaginas`, `Setor`, `Grupo` e `ColecaoDeMapas`), com guarda defensiva sem croqui aberto.

#### Scenario: Listagem de croquis abertos, em andamento e oficiais sem croqui aberto
- **WHEN** o Editor Aresta está na `TelaDeCarregamento` (sem croqui aberto) e o cliente MCP chama `aresta_listar_croquis`
- **THEN** o servidor já ativo responde imediatamente com as listas `abertos` (`[]`), `experimentais` (rascunhos locais) e `oficiais` (repositório de produção filtrável por `filtro`)

#### Scenario: Abertura ou criação de croqui a partir da Tela de Carregamento
- **WHEN** o Editor Aresta está na `TelaDeCarregamento` (com o servidor MCP ativo na porta primária) e o usuário pela interface gráfica ou o cliente MCP abre, importa ou cria um croqui
- **THEN** o aplicativo fecha a `TelaDeCarregamento`, abre a `JanelaPrincipal` reutilizando a mesma instância e porta do `ServidorMCP` (sem reiniciar o servidor HTTP nem derrubar conexões ativas), atualiza o estado para `croqui_aberto=True` com o `id_croqui` carregado e registra as ferramentas de edição do croqui

#### Scenario: Retorno à Tela de Carregamento preservando o Servidor MCP ativo
- **WHEN** o usuário aciona "Abrir Novo" na `JanelaPrincipal` para voltar à `TelaDeCarregamento`
- **THEN** a `JanelaPrincipal` fecha sem encerrar o `ServidorMCP` compartilhado, que volta ao estado `croqui_aberto=False` na mesma porta e continua respondendo às ferramentas globais de gestão de croquis

#### Scenario: Guarda defensiva ao chamar ferramentas de edição sem croqui aberto
- **WHEN** nenhum croqui está aberto no Editor Aresta e o cliente MCP chama uma ferramenta dependente de modelo (como `aresta_obter_arvore`, `aresta_alterar_campo`, `aresta_renderizar_mapa`, `aresta_compilar` ou `aresta_salvar`)
- **THEN** o servidor MCP retorna `isError: True` com mensagem orientando a usar `aresta_listar_croquis` e uma das ferramentas de abertura/criação de croqui

#### Scenario: Particionamento de PDF e pré-alocação de esqueletos com UIDs no croqui
- **WHEN** o cliente MCP chama `aresta_particionar_pdf_croqui` informando `caminho_pdf` e o dicionário `partes` em um croqui aberto
- **THEN** o sistema extrai os sub-PDFs, imagens `.webp` e metadados vetoriais via `PyMuPDF`, cria na árvore Protobuf os esqueletos ausentes (`PaginaTexto` em `paginas.regras.subpaginas`/`paginas.explorar.subpaginas`/`paginas.comunidade.subpaginas`, `Setor`, `Grupo`, `ColecaoDeMapas`) com `UID`s NanoID válidos (preservando os `UID`s existentes em caso de atualização) e retorna o mapeamento `parte -> {uid, caminho_pdf, imagens}`

### Requirement: Criação Ergonômica de Páginas do Croqui via MCP (aresta_criar_pagina_croqui)
O servidor MCP MUST disponibilizar `aresta_criar_pagina_croqui` (`requer_croqui=True`) para criar subpáginas ou definir o conteúdo base em `Croqui.paginas` (`secao ∈ {"regras", "explorar", "comunidade"}`, `destino ∈ {"subpagina", "conteudo_base"}`, padrão `"subpagina"`), sanitizando o nome `.md`, rejeitando `uid` do chamador, gerando NanoID via `gerar_uid()`, empilhando no `QUndoStack` e retornando `uid`, `caminho` e `arquivo`.

#### Scenario: Criação de página em seção estruturada com NanoID gerado pelo servidor
- **WHEN** o cliente MCP chama `aresta_criar_pagina_croqui(secao="regras", titulo="Código de Conduta", conteudo_markdown="# Conduta\nRespeite o local.", subtitulo="Boas práticas")`
- **THEN** o servidor gera um `uid` NanoID 14c via CSPRNG, cria a `PaginaTexto` em `Croqui.paginas.regras.subpaginas` com `ArquivoMarkdown` hidratado e `caminho_novo="codigo_de_conduta.md"`, empilha o comando no `QUndoStack`, reindexa `IndiceUidsModel` e retorna `{status: "ok", secao: "regras", destino: "subpagina", uid: "<nanoid>", caminho: "paginas.regras.subpaginas.<idx>", arquivo: "codigo_de_conduta.md"}`

#### Scenario: Definição da capa inline de Explorar via aresta_criar_pagina_croqui
- **WHEN** o cliente MCP chama `aresta_criar_pagina_croqui(secao="explorar", destino="conteudo_base", conteudo_markdown="![Capa](imagens/capa.webp)\nBem-vindo!")` (ou `destino="conteudo_base"` em `"regras"` ou `"comunidade"`)
- **THEN** o servidor define `Croqui.paginas.<secao>.conteudo` via `QUndoStack` com `caminho_novo="<secao>.md"` (ou `nome_arquivo` sanitizado se informado) e retorna `{status: "ok", secao: "<secao>", destino: "conteudo_base", uid: "", caminho: "paginas.<secao>.conteudo", arquivo: "<secao>.md"}`

#### Scenario: Rejeição fail-fast ao informar seção inválida ou título ausente
- **WHEN** o cliente MCP chama `aresta_criar_pagina_croqui` com `secao` fora de `{"regras", "explorar", "comunidade"}` (incluindo `"capa"` legado), com `destino` fora de `{"subpagina", "conteudo_base"}`, ou sem `titulo` preenchido quando `destino == "subpagina"`
- **THEN** o servidor lança erro antes de empilhar qualquer comando na `QUndoStack` e retorna `isError: True` com mensagem descritiva
