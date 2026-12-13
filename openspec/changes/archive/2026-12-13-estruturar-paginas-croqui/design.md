# Design

## Context

Conforme motivado em `proposal.md` (*Why*), hoje `Croqui.botoes` armazena uma lista plana de botões Markdown que o `aresta_app` classifica em tempo de execução por palavras-chave em `categorizacao_pico.dart`, tornando imprevisível para os mantenedores de croquis onde cada conteúdo aparece. O endpoint público de distribuição encontra-se na versão `v4` (`serving.arestaclimb.com/v4/`), e a migração `0007_unificar_pico_em_croqui.py` consolidou o padrão de evolução *non-breaking* com dual-write no último passo de `compilar_croqui()`, carimbo `ultima_migracao` no `GerenciadorDiario` e guardião AST (`tests/contrato_campos_deprecados_protobuf_test.py`).

## Goals / Non-Goals

**Goals:**
- Substituir `Croqui.botoes` pelo sub-proto estruturado `Croqui.paginas` (`PaginasCroqui` com `capa`, `regras`, `explorar` e `comunidade`) em `aresta_api`, no Editor Desktop, no servidor MCP, no motor Hillclimb, no catálogo SQLite e nos 43 croquis de `database/`.
- Manter compatibilidade binária integral no endpoint `v4` (`AFETA_VERSAO_SERVING = False`) por meio de síntese determinística de `botoes` no instante final de `compilar_croqui()`, com paridade 1:1 entre `compilado.binarypb` e `compilado.yaml`.
- Expor `aresta_criar_pagina_croqui` no servidor MCP e endurecer *fail-fast* todas as ferramentas de criação de entidades com `uid` para rejeitar `uid`s fornecidos por agentes, garantindo geração exclusiva via CSPRNG (`gerar_uid()`).
- Evoluir o motor Hillclimb (`avaliador_nota_qualidade.py`) para pontuar páginas canônicas nas seções corretas (`explorar`, `regras`, `capa`, `comunidade`).

**Non-Goals:**
- Mover campos estruturados existentes na raiz de `Croqui` (`setores_ou_grupos`, `mapas_gerais`, `mapa_navegacao`, `localizacao`, `url_google_maps`, `creditos`, `nome_associacao`, `chave_pix_manutencao`, `patrocinadores`) para dentro de `PaginasCroqui`.
- Criar páginas Markdown na seção de Setores (Setores leva diretamente à navegação de setores/grupos/mapas do croqui).
- Refatorar neste repositório as telas Flutter de `../aresta_app` (Fase 2 desacoplada: hub na ordem `Regras → Setores → Explorar → Comunidade`, seções vazias ocultas, abertura direta para 1 item em `Regras`/`Comunidade`, remoção de `categorizacao_pico.dart`, `RegrasBottomSheet` e `TextCarouselNode`).
- Remover definitivamente `Croqui.botoes`, `Botao` e `DestinoBotao` do `.proto` nesta mudança (remoção reservada à Fase 3 pós-adoção mobile).

## Decisions

### 1. Sub-proto `PaginasCroqui` + `PaginaTexto` em `aresta_api/proto/croqui.proto`

- **Escolha:** Adicionar `PaginasCroqui paginas = 33` em `Croqui` (com `MensagemFormatoUi.SEPARADO` e rótulo `"Páginas do Croqui"`), contendo:
  - `ArquivoMarkdown capa = 1 [(aresta.texto_na_ui) = "Capa (Explorar)"];`
  - `repeated PaginaTexto regras = 2 [(aresta.texto_na_ui) = "Regras"];`
  - `repeated PaginaTexto explorar = 3 [(aresta.texto_na_ui) = "Explorar"];`
  - `repeated PaginaTexto comunidade = 4 [(aresta.texto_na_ui) = "Comunidade"];`
- Cada `PaginaTexto` (`MensagemFormatoUi.SEPARADO`, `mensagem_texto_na_ui = "Página"`) contém `uid = 1` (`INVISIVEL`), `titulo = 2` (`titulo_na_ui = true`), `subtitulo = 3` (opcional) e `conteudo = 4` (`ArquivoMarkdown`).
- `Croqui.botoes = 14`, `Botao` e `DestinoBotao` recebem `deprecated = true` e `INVISIVEL`.
- **Racional e Alternativas:**
  - *Alternativa descartada (4 listas `repeated` diretamente na raiz de `Croqui`):* Poluiria o primeiro nível da árvore de navegação do Editor com 4 pastas extras ao lado de `Mapas Gerais`, `Mapa de Navegação` e `Setores ou Grupos`. Agrupar sob `PaginasCroqui` deixa imediatamente claro para o autor onde vive toda a estrutura de páginas informativas do app.
  - *Eliminação do wrapper `DestinoBotao`:* Desde a migração `0003` (`mapas_gerais`), 100% dos 181 botões da base apontam exclusivamente para `ArquivoMarkdown`. Colocar `ArquivoMarkdown conteudo = 4` diretamente em `PaginaTexto` simplifica o YAML, o Editor e o MCP.
  - *Renderização limpa na árvore do Editor:* `ProtobufTreeViewAdapter` sempre expõe o nó `paginas` sob `Croqui` (mesmo em croquis recém-criados) e trata `ArquivoMarkdown` (`ONEOF_CONTEUDO` cujo `conteudo` é escalar `string`) como editado inline no formulário do pai (`PaginasCroqui` para `capa`, `PaginaTexto` para `conteudo`), evitando nós-filho redundantes na árvore.

### 2. Regras de Classificação da Migração `0008_estruturar_paginas_croqui.py`

- **Escolha:** Script puro e idempotente (`AFETA_VERSAO_SERVING = False`, `MIGRATION_ID = 8`) aplicando exatamente o mapeamento revisado pelo mantenedor sobre os 181 botões dos 43 croquis:
  1. **`paginas.capa`:** botão com `"capa"` no título (exceto `"contra capa"` / `"contracapa"`) **ou** cujo caminho de arquivo seja `capa.md` (capturando inclusive os botões titulados `"Informações"` de `diamaboulder` e `pocos_de_caldas_veu`). Se houver mais de um candidato a capa no mesmo croqui, o primeiro vira `paginas.capa` e eventual excedente vai para `paginas.explorar`.
  2. **`paginas.regras`:** títulos contendo `regra`, `ética`/`etica`, `conduta`, `aviso`, `advertência`/`advertencia`, `segurança`/`seguranca`, `mínimo impacto`/`minimo impacto`, `preservação`/`preservacao`, `orientações`/`orientacoes`, `recomendações`/`recomendacoes`, `responsabilidade` ou `observações importantes`/`observacoes importantes`.
  3. **`paginas.comunidade`:** títulos contendo `crédito`/`credito`, `agradecimento`, `parceir`/`parceri`, `patrocinador`, `apoio`, `apoiador`, `contato`, `comunidade`, `associação`/`associacao`, `comércio`/`comercio`, `hospedagem`, `onde ficar`, `pousada`, `autor`, `ficha técnica`/`ficha tecnica`, `manutenção`/`manutencao`, `telefones`, `referência`/`referencia`, `fontes` ou `artista`.
  4. **`paginas.explorar`:** todos os demais (introdução, apresentação, como chegar, acesso, localização, história, geologia, sobre o local, legenda, como usar o guia, contracapa, poema, considerações finais, etc.).
- Todos os `uid`s NanoID existentes e caminhos `.md` são preservados intactos; a chave `botoes` é removida e `ultima_migracao` passa para `8`.

### 3. Compilação Dual-Write `v4` no Último Instante

```mermaid
flowchart TD
    A["croqui.yaml (com paginas) + arquivos .md"] --> B["Expansão de paginas.capa, regras, explorar, comunidade + setores/mapas"]
    B --> C["Auditoria UIDs + Precomputados + Splines SVG"]
    C --> D["sintetizar_retrocompatibilidade_paginas_v4(croqui_data)"]
    D --> E["sintetizar_retrocompatibilidade_pico_v4(croqui_data)"]
    E --> F["compilado.binarypb + compilado.yaml (paridade 1:1 em v4)"]
```

- **Escolha:** `sintetizar_retrocompatibilidade_paginas_v4(croqui_data)` é executada imediatamente antes de `sintetizar_retrocompatibilidade_pico_v4(croqui_data)` e popula `croqui_data["botoes"]` com:
  1. Se `paginas.capa` tiver conteúdo: `{"texto": "Capa", "destino": {"secao_textual": dict(capa)}}` (preservando o comportamento inline de capa nos clientes `v4` atuais).
  2. Para cada seção na ordem `("regras", "explorar", "comunidade")` e cada `PaginaTexto` na ordem original: `{"uid": p["uid"], "texto": p["titulo"], "destino": {"secao_textual": dict(p["conteudo"])}}`.
- **Racional:** Como o app `v4` já publicado continua lendo `croqui.botoes`, nenhum usuário em versão antiga perde conteúdo; simultaneamente, `compilado.yaml` reflete 100% do binário enviado em produção.

### 4. Rejeição Fail-Fast de `uid` na Criação via MCP e Ferramenta `aresta_criar_pagina_croqui`

- **Escolha:**
  - Introduzir função pura `_validar_ausencia_uid_em_criacao(desc_msg, dados)` chamada por `_instanciar_mensagem_de_dict(..., proibir_uid=True)` no fluxo de criação (`aresta_adicionar_repeated`), que percorre recursivamente o dicionário de entrada e lança `ValueError` se qualquer mensagem com campo `uid` no descritor tiver recebido chave `"uid"` (vazia ou não).
  - *Atenção à distinção criação vs. substituição em `aresta_alterar_campo`:* `aresta_alterar_campo` aceita substituição declarativa de listas `repeated` onde itens existentes preservam seus `uid`s (requisito existente de `editor-controle-mcp`). Portanto `proibir_uid=True` aplica-se à **criação** (`aresta_adicionar_repeated` e `aresta_criar_pagina_croqui`), enquanto `aresta_alterar_campo` continua preservando `uid`s existentes em substituições e gerando via `gerar_uid()` para novos itens sem `uid`.
  - Criar `aresta_criar_pagina_croqui(secao, conteudo_markdown, titulo="", subtitulo="", nome_arquivo="")` que sanitiza o nome do arquivo via `garantir_nome_arquivo_md_seguro`, gera o `uid` via `gerar_uid()`, empilha `CmdAlterarCampo` (para `"capa"`) ou `CmdAdicionarRepeated` (para `"regras"`/`"explorar"`/`"comunidade"`) no `QUndoStack`, reindexa `IndiceUidsModel` e retorna `{status, secao, uid, caminho, arquivo}`.

### 5. Evolução do Motor Hillclimb (`avaliador_nota_qualidade.py`)

- **Escolha:**
  - `etapa1_instrucoes_acesso` (`1000` pts): avalia existência de página textual não vazia em `paginas.explorar`.
  - `etapa2_pagina_regras` (`100` pts — nova tarefa na Etapa 2): avalia existência de ao menos 1 página textual não vazia em `paginas.regras`.
  - `etapa3_capa_explorar` (`10` pts — nova tarefa na Etapa 3): avalia `paginas.capa` preenchida com conteúdo não vazio.
  - `etapa3_paginas_comunidade` (`10` pts — nova tarefa na Etapa 3): avalia existência de ao menos 1 página textual não vazia em `paginas.comunidade`.
- Todas referenciam `aresta_criar_pagina_croqui` no catálogo declarativo e apontam ações rápidas para os caminhos corretos sob `page:dados/node:root/node:Croqui/node:paginas`.

## Risks / Trade-offs

- **[Pequeno acréscimo de payload em `compilado.binarypb` durante convivência `v4`]** → Mitigação: páginas Markdown são puramente texto (imagens são `.webp` externas), adicionando poucos KB por croqui; será eliminado na Fase 3 ao remover `sintetizar_retrocompatibilidade_paginas_v4` e reservar tag `14`.
- **[Quebra de testes legados que esperavam `croqui.botoes` ou `nota_maxima` fixa no Hillclimb]** → Mitigação: atualizar todos os testes e o guardião AST na mesma mudança, mantendo 100% de cobertura comportamental e passando `pytest`, `mypy` e `ruff`.
- **[Agentes/skills antigos tentando escrever em `botoes` ou passar `uid` em `aresta_adicionar_repeated`]** → Mitigação: atualizar `docs/mcp.md` e todas as skills afetadas em `.agents/skills/` na mesma entrega; erros *fail-fast* do MCP orientam explicitamente o uso de `paginas` e `aresta_criar_pagina_croqui`.

## Migration Plan

1. **Fase 1 (esta change em `aresta_api` + `aresta_db`):**
   - Atualizar `aresta_api/proto/croqui.proto`, gerar bindings, validar testes e fazer merge em `aresta_api`.
   - Implementar migração `0008`, compilador dual-write `v4`, catálogo SQLite, Editor, MCP, Hillclimb, serving e testes de contrato (AST + descritor) sob TDD.
   - Migrar todos os 43 croquis em `database/`, recompilar `generated/` com `scripts/deploy_generated.py` e validar `pytest`, `mypy` e `ruff`.
2. **Fase 2 (repositório `../aresta_app`, desacoplada):**
   - Atualizar submódulo `aresta_api`, renderizar diretamente `Croqui.paginas` (`Regras → Setores → Explorar → Comunidade`, seções vazias ocultas, 1 card por página, abertura direta para 1 item em `Regras`/`Comunidade`) e remover `categorizacao_pico.dart`, `RegrasBottomSheet` e `TextCarouselNode`.
3. **Fase 3 (limpeza pós-adoção mobile, ainda em `v4`):**
   - Após `hard_min_version` alcançar a Fase 2, remover `sintetizar_retrocompatibilidade_paginas_v4`, `Botao` e `DestinoBotao`, declarando `reserved 14; reserved botoes;` em `Croqui`.
