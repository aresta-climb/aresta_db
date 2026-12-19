# paginas-estruturadas-croqui Specification

## Purpose

Define o modelo estruturado de páginas informativas do croqui (`PaginasCroqui` e `PaginaTexto` em `croqui.proto`), sua migração determinística a partir de `Croqui.botoes`, a síntese *non-breaking* de retrocompatibilidade `v4` na compilação e a exibição dedicada no Editor Aresta e no catálogo SQLite.

## Requirements

### Requirement: Modelo Estruturado de Páginas do Croqui no Protobuf
O contrato `croqui.proto` SHALL modelar `Croqui.paginas` (`PaginasCroqui`, tag `33`, `MensagemFormatoUi.TRANSPARENTE = 8`) com três `SecaoPaginas` (`SEPARADO`): `regras = 5`, `explorar = 6` e `comunidade = 7` (tags `1..4` e `capa` reservados). Cada `SecaoPaginas` SHALL conter `conteudo` (`ArquivoMarkdown`) e `repeated PaginaTexto subpaginas` (`uid` `INVISIVEL`, `titulo`, `subtitulo`, `conteudo`). `Croqui.botoes`, `Botao` e `DestinoBotao` SHALL permanecer `deprecated = true` e `INVISIVEL`.

#### Scenario: Serialização de PaginasCroqui e ocultação do legado na UI
- **WHEN** um `Croqui` possui conteúdos base e subpáginas nas seções `paginas.regras`, `paginas.explorar` e `paginas.comunidade`
- **THEN** o esquema Protobuf serializa e desserializa integralmente `conteudo` e `subpaginas` de cada `SecaoPaginas` preservando `uid`, `titulo`, `subtitulo` e `conteudo`
- **AND** `PaginasCroqui` expõe `MensagemFormatoUi.TRANSPARENTE`, reservando tags `1..4` e o nome `capa`
- **AND** `Croqui.botoes`, `Botao` e `DestinoBotao` constam como `deprecated = true` e `INVISIVEL` nos descritores Protobuf, ficando ocultos na árvore e nos formulários do Editor Aresta

### Requirement: Migração Idempotente 0008 de Botões Legados para Páginas Estruturadas
O sistema SHALL fornecer `0008_estruturar_paginas_croqui.py` (`AFETA_VERSAO_SERVING = False`, `MIGRATION_ID = 8`) para converter `botoes` de `croqui.yaml` em `paginas` (`capa`, `regras`, `explorar`, `comunidade`) segundo a classificação canônica revisada, preservando `uid`s e caminhos `.md`, removendo a chave `botoes` e gravando `ultima_migracao: 8`.

#### Scenario: Migração completa de croqui legado preservando UIDs e ordem relativa
- **WHEN** a migração `0008` é executada sobre um `croqui.yaml` com botões de capa (incluindo botão titulado `"Informações"` apontando para `capa.md`), regras, como chegar, hospedagem, telefones úteis e créditos
- **THEN** o arquivo `capa.md` é promovido para `paginas.capa`, as regras vão para `paginas.regras`, hospedagem/telefones úteis/créditos vão para `paginas.comunidade` e como chegar vai para `paginas.explorar`, todos preservando seus respectivos `uid`s e caminhos `.md`
- **AND** a chave `botoes` é removida da raiz do `croqui.yaml` e `ultima_migracao` é atualizada para `8`
- **AND** executar a migração novamente sobre o mesmo croqui não produz alterações (idempotência)

### Requirement: Compilação Dual-Write v4 sem Breaking Change e Blindagem de Contrato
O compilador (`compilar_croqui`) SHALL expandir e indexar exclusivamente `Croqui.paginas` (`SecaoPaginas.{conteudo,subpaginas}`, mantendo `tipo = "botao"` e `uid` no `catalogo_aresta`), sintetizando `botoes` no instante final antes da gravação de `compilado.binarypb` e `compilado.yaml` (paridade 1:1 em `v4`). O guardião AST SHALL proibir uso de `Croqui.botoes`, `Botao` e `DestinoBotao` fora da síntese `v4`.

#### Scenario: Paridade 1:1 do dual-write v4 entre compilado.binarypb e compilado.yaml
- **WHEN** um croqui contendo `paginas.explorar.conteudo`, `paginas.regras.conteudo`, `paginas.comunidade.conteudo` e subpáginas em `subpaginas` é compilado por `compilar_croqui()`
- **THEN** tanto `compilado.binarypb` quanto `compilado.yaml` contêm `paginas` integralmente expandido com Markdown inline e `botoes` sintetizado com `"Capa"` (de `explorar.conteudo`), `"Regras"` (de `regras.conteudo`), `"Comunidade"` (de `comunidade.conteudo`) e cada item de `subpaginas` preservando `uid`, `texto == titulo` e `destino.secao_textual.conteudo == conteudo.conteudo`
- **AND** o catálogo SQLite gerado inclui cada `PaginaTexto` de `subpaginas` com seu `uid` e `nome == titulo`

#### Scenario: Bloqueio estático de uso de botoes/Botao fora da síntese v4
- **WHEN** a suíte de testes de contrato AST inspeciona os módulos Python de produção e testes em `editor/`, `scripts/`, `serving/`, `geoespacial/` e `coleta_de_betas/`
- **THEN** qualquer acesso a `.botoes`, instanciação de `Botao`/`DestinoBotao` ou escrita em chave `"botoes"` fora da função de síntese `v4` e dos testes de retrocompatibilidade do compilador é rejeitado como violação de contrato

### Requirement: Migração Idempotente 0009 para Seções Simétricas de Páginas
O sistema SHALL fornecer `0009_estruturar_secoes_paginas.py` (`AFETA_VERSAO_SERVING = False`, `MIGRATION_ID = 9`) para converter `paginas` para `SecaoPaginas` (`conteudo` + `subpaginas`), promovendo `capa` para `explorar.conteudo`, promovendo listas unitárias de `regras`/`comunidade` para `conteudo` base, preservando listas múltiplas e itens de `explorar` em `subpaginas`, sem alterar arquivos `.md`, e gravando `ultima_migracao: 9`.

#### Scenario: Promoção de capa e itens unitários de regras e comunidade preservando subpáginas de explorar
- **WHEN** a migração `0009` é executada sobre um `croqui.yaml` com `paginas.capa`, 1 item em `paginas.regras`, 1 item em `paginas.comunidade` e 2 itens em `paginas.explorar`
- **THEN** `paginas.capa` é movido para `paginas.explorar.conteudo`, o item único de `regras` é promovido para `paginas.regras.conteudo` (sem `subpaginas`), o item único de `comunidade` é promovido para `paginas.comunidade.conteudo` (sem `subpaginas`), e os 2 itens de `explorar` permanecem em `paginas.explorar.subpaginas` preservando seus `uid`s e caminhos `.md`
- **AND** `ultima_migracao` é atualizada para `9`
- **AND** executar a migração novamente sobre o mesmo croqui não produz alterações (idempotência)

#### Scenario: Preservação de múltiplas páginas em regras e comunidade como subpaginas
- **WHEN** a migração `0009` é executada sobre um `croqui.yaml` com 2 ou mais itens em `paginas.regras` ou `paginas.comunidade`
- **THEN** todos os itens permanecem em ordem sob `subpaginas` da respectiva seção preservando integralmente seus `uid`s, títulos, subtítulos e caminhos `.md`
