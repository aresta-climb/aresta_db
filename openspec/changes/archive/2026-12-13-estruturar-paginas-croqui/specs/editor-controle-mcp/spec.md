# Spec Delta

## ADDED Requirements

### Requirement: Criação Ergonômica de Páginas do Croqui via MCP (aresta_criar_pagina_croqui)
O servidor MCP MUST disponibilizar `aresta_criar_pagina_croqui` (`requer_croqui=True`) para criar ou atualizar páginas em `Croqui.paginas` (`capa`, `regras`, `explorar`, `comunidade`), gerando o nome de arquivo `.md` seguro quando omitido, sem aceitar `uid` do chamador, gerando NanoID 14c via CSPRNG (`gerar_uid()`), empilhando no `QUndoStack` e retornando `uid`, `caminho` e `arquivo`.

#### Scenario: Criação de página em seção estruturada com NanoID gerado pelo servidor
- **WHEN** o cliente MCP chama `aresta_criar_pagina_croqui(secao="regras", titulo="Código de Conduta", conteudo_markdown="# Conduta\nRespeite o local.", subtitulo="Boas práticas")`
- **THEN** o servidor gera um `uid` NanoID 14c via CSPRNG, cria a `PaginaTexto` em `Croqui.paginas.regras` com `ArquivoMarkdown` hidratado e `caminho_novo="codigo_de_conduta.md"`, empilha o comando no `QUndoStack`, reindexa `IndiceUidsModel` e retorna `{status: "ok", secao: "regras", uid: "<nanoid>", caminho: "paginas.regras.<idx>", arquivo: "codigo_de_conduta.md"}`

#### Scenario: Definição da capa inline de Explorar via aresta_criar_pagina_croqui
- **WHEN** o cliente MCP chama `aresta_criar_pagina_croqui(secao="capa", conteudo_markdown="![Capa](imagens/capa.webp)\nBem-vindo!")`
- **THEN** o servidor define `Croqui.paginas.capa` via `QUndoStack` com `caminho_novo="capa.md"` (ou `nome_arquivo` sanitizado se informado) e retorna `{status: "ok", secao: "capa", uid: "", caminho: "paginas.capa", arquivo: "capa.md"}`

#### Scenario: Rejeição fail-fast ao informar seção inválida ou título ausente
- **WHEN** o cliente MCP chama `aresta_criar_pagina_croqui` com `secao` fora de `{"capa", "regras", "explorar", "comunidade"}` ou sem `titulo` preenchido para uma seção que não é `"capa"`
- **THEN** o servidor lança erro antes de empilhar qualquer comando na `QUndoStack` e retorna `isError: True` com mensagem descritiva

### Requirement: Proibição Fail-Fast de UID Enviado pelo Agente na Criação de Entidades via MCP
Em qualquer ferramenta MCP que crie novas entidades Protobuf dotadas de `uid` (`aresta_adicionar_repeated` e `aresta_criar_pagina_croqui`), o servidor MUST rejeitar *fail-fast* qualquer payload de criação que informe o campo `uid` (inclusive em submensagens aninhadas), gerando todos os `uid`s exclusivamente via `gerar_uid()` e retornando os `uid`s gerados e o caminho na árvore.

#### Scenario: Rejeição fail-fast ao enviar uid em aresta_adicionar_repeated
- **WHEN** o cliente MCP chama `aresta_adicionar_repeated` tentando inserir um item (ou lista em `valores`) que contenha `"uid"` preenchido no objeto de entrada ou em um sub-item aninhado (como `PaginaTexto`, `Setor`, `Escalada` ou `PontoDeInteresse`)
- **THEN** o servidor rejeita a chamada com `ValueError` antes de mutar o `CroquiModel` ou empilhar qualquer comando na `QUndoStack`, informando que `uid`s são gerados exclusivamente pelo servidor

#### Scenario: Criação limpa sem uid retorna uid gerado e caminho na árvore
- **WHEN** o cliente MCP chama `aresta_adicionar_repeated` omitindo `uid` para criar uma `PaginaTexto`, `Escalada`, `Setor` ou `PontoDeInteresse`
- **THEN** o servidor gera um NanoID 14c válido via `gerar_uid()`, empilha o comando no `QUndoStack`, atualiza `IndiceUidsModel` e retorna `uid`, `uid_gerado`, `uids_gerados` e `caminho` na árvore

## MODIFIED Requirements

### Requirement: Ativação na Tela de Seleção, Gestão de Croquis e Guarda sem Croqui Aberto
O servidor MCP primário MUST iniciar na `TelaDeCarregamento` e permanecer ativo na mesma porta durante toda a sessão (sem `processEvents`), expondo `aresta_listar_croquis`, `aresta_abrir_croqui_existente`, `aresta_importar_croqui_oficial`, `aresta_criar_novo_croqui` e `aresta_particionar_pdf_croqui` (pré-alocando esqueletos em `PaginasCroqui`, `Setor`, `Grupo` e `ColecaoDeMapas`), com guarda defensiva sem croqui aberto.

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
- **THEN** o sistema extrai os sub-PDFs, imagens `.webp` e metadados vetoriais via `PyMuPDF`, cria na árvore Protobuf os esqueletos ausentes (`PaginaTexto` em `paginas.regras`/`paginas.explorar`/`paginas.comunidade`, `Setor`, `Grupo`, `ColecaoDeMapas`) com `UID`s NanoID válidos (preservando os `UID`s existentes em caso de atualização) e retorna o mapeamento `parte -> {uid, caminho_pdf, imagens}`
