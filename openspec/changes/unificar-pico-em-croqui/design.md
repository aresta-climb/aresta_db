# Design

## Context

Conforme estabelecido em `proposal.md` (*Why*), todos os 43 croquis de `database/` possuem exatamente um item em `picos`, o esquema relacional `catalogo.sql` (SQLite local e Cloudflare D1 da vitrine web) já opera de forma achatada por `croqui_uid`, e o endpoint público de distribuição encontra-se na versão `v4` (`serving.arestaclimb.com/v4/`), preservada pelas migrações `0005` e `0006` via `AFETA_VERSAO_SERVING = False`.

Toda compilação de croquis no ecossistema — tanto no pipeline de CI/deploy (`scripts/deploy_generated.py`) quanto no salvamento e Live Preview do Editor Desktop (`editor/core/croqui_experimental.py`) — converge para um único ponto de serialização em `compilar_croqui()` (`scripts/preparar_submissao_lib.py`).

## Goals / Non-Goals

**Goals:**
- Eliminar `Pico` do modelo de trabalho em `database/*/croqui.yaml`, no Editor Desktop, no servidor MCP, nos módulos geoespaciais/betas e nas skills de agentes, concentrando 100% dos dados na mensagem raiz `Croqui`.
- Evoluir o endpoint `v4` sem *breaking change* binária (`AFETA_VERSAO_SERVING = False`), garantindo que `compilado.binarypb` e `compilado.yaml` reflitam exatamente o mesmo payload final em produção (com campos novos na raiz + campos legados espelhados em `picos[0]` e `descricao`).
- Impedir qualquer corrupção de histórico Undo/Redo em rascunhos locais antes ou depois da migração por meio de carimbo explícito de `ultima_migracao` nos arquivos de diário.
- Garantir cobertura automática contra regressões via introspecção dinâmica do descritor `Pico.DESCRIPTOR` e auditoria estática AST.

**Non-Goals:**
- Alterar tabelas de `aresta_api/sql/catalogo.sql` ou contratos REST de `aresta_api/openapi/*.yaml` (que já são achatados por `croqui_uid`) ou modificar código de `aresta_backend`.
- Refatorar neste repositório as views do aplicativo Flutter (`../aresta_app`), que ocorrerá de forma desacoplada na Fase 2 do ciclo `v4`.
- Remover definitivamente os tags `3` (`descricao`) e `6` (`picos`) do `.proto` nesta mudança (remoção reservada para a Fase 3, após a adoção da futura release do `aresta_app`).

## Decisions

### 1. Manutenção de `Croqui` como Mensagem Raiz e Layout de Tags em `aresta_api`

- **Escolha:** Manter `Croqui` como nome da mensagem raiz (`croqui.proto`) e `croqui.yaml` como arquivo raiz em disco, promovendo os campos de `Pico` para novas tags numéricas (`19..32`) na ordem de renderização do formulário (`ProtobufWidgetFactory`) e renomeando as submensagens auxiliares sem o sufixo `Pico` (`PrecomputadosCroqui`, `MapaNavegacao`, `Estacionamento`, `MalhaEstrada`).
- **Racional e Alternativas:**
  - *Alternativa descartada (renomear `Croqui` para `Pico`):* No domínio real existem múltiplos guias independentes para um mesmo maciço físico (ex.: `Bocaina Boulders` vs `Bocaina Esportivas`, `Pedra Rachada` vs `Setor Horizonte`), além de metadados estritamente editoriais (`creditos`, `publicar_croqui`, `status_desenho_extraivel`). Renomear para `Pico` quebraria ~15.000 referências, 43 arquivos `croqui.yaml` e criaria divergência com `catalogo_croquis` e `/croquis`.
  - *Ordem no topo de `Croqui`:* `uid = 17` (`INVISIVEL`), `nome = 2` (`titulo_na_ui = true`), `cidade = 19`, `estado = 20`, `resumo = 21` (`TEXTO_LONGO`), `localizacao = 22`, `url_google_maps = 23`, `caminho_thumbnail = 8`, `creditos = 4`, `publicar_croqui = 16`, seguidos por `botoes = 14`, `mapas_gerais = 24`, `mapa_navegacao = 25`, `setores_ou_grupos = 26`, campos `avancado = true` (`id = 1`, `nome_associacao = 27`, `url_filiacao_associacao = 28`, `chave_pix_manutencao = 29`, `patrocinadores = 30`, `revisado_manualmente = 9`, `revisado_bounding_circle = 11`, `status_desenho_extraivel = 13`) e internos `INVISIVEL` (`precomputados = 31`, `malha_estrada = 32`, `curadoria_betas = 18`, `arquivos_externos = 7`, `ultima_migracao = 15`).
  - *Compatibilidade wire format nas submensagens renomeadas:* Como o binário Protobuf codifica apenas números de tags e wire types (nunca nomes de tipos de mensagem), renomear `PrecomputadosPico` → `PrecomputadosCroqui`, `MapaNavegacaoPico` → `MapaNavegacao`, `EstacionamentoPico` → `Estacionamento` e `MalhaEstradaPico` → `MalhaEstrada` mantendo suas tags internas intactas preserva 100% de compatibilidade binária com clientes `v4` já publicados. Atualizam-se também as anotações `(aresta.mensagem)` em `ArquivoMapaNavegacao` (`"aresta.MapaNavegacao"`) e `ArquivoMalhaEstrada` (`"aresta.MalhaEstrada"`).
  - *Campos legados ocultos:* `Croqui.descricao = 3`, `Croqui.picos = 6`, `message Pico` e `ResumoCroqui.descricao = 3` permanecem com `deprecated = true` e `(aresta.formato_na_ui) = INVISIVEL` / `(aresta.mensagem_formato_na_ui) = INVISIVEL`, desaparecendo automaticamente do `ProtobufTreeViewAdapter` e do `ProtobufWidgetFactory`. Em `ResumoCroqui` (`indice.proto`), adicionam-se `resumo = 13`, `cidade = 14` e `estado = 15`.

### 2. Pipeline de Compilação com Dual-Write `v4` no Último Instante e Paridade `compilado.yaml`

- **Escolha:** Executar todo o processamento de compilação uma única vez sobre a estrutura unificada da raiz de `Croqui` e injetar o espelho `v4` (`picos[0]` e `descricao`) apenas no último passo de `compilar_croqui()`, imediatamente antes de serializar **tanto** `compilado.binarypb` **quanto** `compilado.yaml`.

```mermaid
flowchart TD
    A["croqui.yaml unificado + arquivos .md/.yaml"] --> B["Expansão de botões, setores_ou_grupos, mapas_gerais, malha_estrada e mapa_navegacao na raiz"]
    B --> C["Compatibilidade de POIs/Referências + Dimensões de Mapas + PrecomputadosCroqui + Splines SVG (1x só)"]
    C --> D["Limpeza de curadoria_betas + sintetizar_retrocompatibilidade_pico_v4(croqui_data)"]
    D --> E["ParseDict -> croqui_msg.SerializeToString() em compilado.binarypb"]
    D --> F["serializar_yaml(croqui_data) em compilado.yaml (espelho 1:1 exato de produção)"]
```

- **Racional e Alternativas:**
  - *Alternativa descartada (breaking change `v7` imediata):* Acoplaria o deploy do `aresta_db` e o Live Preview do Editor ao lançamento simultâneo nas lojas mobile e congelaria atualizações de conteúdo para usuários em `v4`.
  - *Alternativa descartada (omitir `picos` de `compilado.yaml`):* Rejeitada porque `compilado.yaml` deve refletir fielmente 100% do conteúdo enviado em `compilado.binarypb` para inspeção e auditoria de deploy.
  - *Zero retrabalho de CPU:* Ao espelhar `picos[0]` somente após `injetar_precomputados` e `precompilar_linhas_mapas_recursivo`, todas as splines Catmull-Rom, dimensões de imagem e estatísticas são calculadas uma única vez e referenciadas identicamente na raiz e em `picos[0]`.

### 3. Regras de Transformação da Migração `0007_unificar_pico_em_croqui.py`

- **Escolha:** Script puro e idempotente (`AFETA_VERSAO_SERVING = False`, `MIGRATION_ID = 7`) operando sobre dicionários YAML com preservação de formatação:
  1. Lê `picos[0]` (quando `picos` existir e não estiver vazio) e remove a chave `picos`.
  2. Mantém `Croqui.nome` (ou usa `picos[0].nome` apenas se `Croqui.nome` estiver vazio).
  3. Move `Croqui.descricao` para `Croqui.resumo` (removendo `descricao` da raiz).
  4. Avalia `picos[0].descricao`:
     - Se estiver vazia, igual a `resumo`, ou for apenas frase curta trivial (< 45 caracteres sem formatação Markdown/imagens, como `"Localizado em Poços de Caldas, MG."` ou `"Corumbá entre Arcos e Pains"` quando `resumo` já descreve o local), não cria arquivo extra desnecessário (se `resumo` estiver vazio, aproveita o texto curto em `resumo`).
     - Caso contenha descrição Markdown substantiva, grava o arquivo `sobre_o_local.md` (ou `sobre_o_local_<n>.md` se o nome já existir em disco) com cabeçalho SPDX `ODbL-1.0` e anexa um item em `botoes` com `uid` NanoID de 14 caracteres (`gerar_uid()`), `texto: "Sobre o Local"` e `destino: { secao_textual: { caminho: "sobre_o_local.md" } }`.
  5. Promove `cidade`, `estado`, `localizacao`, `url_google_maps`, `nome_associacao`, `url_filiacao_associacao`, `chave_pix_manutencao`, `patrocinadores`, `mapas_gerais`, `mapa_navegacao`, `malha_estrada` e `setores_ou_grupos` para a raiz reordenando as chaves canonicamente e definindo `ultima_migracao: 7`.

### 4. Carimbo de Versão de Migração no `GerenciadorDiario`

- **Escolha:** Gravar um registro sentinela inicial `{"__controle_diario__": "versao_migracao", "ultima_migracao": int}` ao iniciar/consolidar `diario_pendente.bin` e `diario_salvo.bin`, expondo um método explícito `validar_ou_invalidar_versao_migracao(ultima_migracao_esperada: int) -> bool` em `GerenciadorDiario`.
- **Racional:** Hoje `area_principal.py` limpa o diário apenas quando `pacote.houve_migracao` é `True`. Se um colaborador receber um `croqui.yaml` já em `ultima_migracao: 7` via `git pull` / sincronização de PR enquanto sua pasta local de rascunho ainda retiver um `diario_*.bin` gravado na versão `6` (com caminhos `picos.0...`), `houve_migracao` seria `False`. Validar o carimbo da versão diretamente contra `croqui.ultima_migracao` na abertura elimina essa brecha para qualquer migração passada ou futura.

### 5. Dupla Blindagem de Testes de Contrato (Descritor + AST)

- **Escolha:**
  1. **Introspecção de Descritor:** Teste dedicado iterando sobre `croqui_pb2.Pico.DESCRIPTOR.fields`: para todo campo de `Pico` (exceto `descricao`), valida que `compilado.binarypb` possui `len(croqui.picos) == 1` com valor idêntico ao campo homônimo da raiz de `Croqui`, que `croqui.descricao == croqui.resumo`, que `ResumoCroqui.descricao == ResumoCroqui.resumo` em `indice.binarypb`, e que `ParseDict(carregar_yaml(compilado.yaml)) == croqui`.
  2. **Guardião AST (`tests/contrato_campos_deprecados_protobuf_test.py`):** Amplia `obter_campos_deprecados_por_mensagem()` e `VisitanteASTCamposDeprecados` sobre `editor/`, `scripts/`, `serving/`, `geoespacial/` e `coleta_de_betas/` para proibir qualquer leitura/escrita de `.picos` ou `.descricao` de `Croqui`/`ResumoCroqui`, excetuando apenas a função isolada `sintetizar_retrocompatibilidade_pico_v4`.

## Risks / Trade-offs

- **[Aumento temporário (~2x) no tamanho de `compilado.binarypb` e `compilado.yaml` durante a convivência `v4`]** → Mitigação: Como imagens `.webp` são externas, o acréscimo real no maior croqui (`pedra_grande`) é de ~375 KB. Na Fase 2 (`aresta_app`), `NormalizadorCroqui` limpará `croqui.picos.clear()` logo após desserializar para zerar o impacto em RAM, e na Fase 3 os campos `3` e `6` serão removidos e reservados (`reserved 3, 6`), retornando os artefatos ao tamanho `1x` via delta-sync normal do `v4`.
- **[Quebra de clientes MCP/skills que passem `indice_pico` ou chamem `aresta_validar_navegacao_pico`]** → Mitigação: Atualizar na mesma mudança todas as skills de `.agents/skills/`, `docs/mcp.md` e os testes de contrato do servidor MCP.
- **[Conflito de merge com changes paralelas na aba `Navegação`]** → Mitigação: Manter a interface pública interna de renderização geográfica (`CanvasGeograficoNavegacao` / `ProvedorTilesSatelite`) desacoplada da origem da mensagem `MapaNavegacao`, alterando no `NavegacaoController` apenas a resolução da raiz `croqui.mapa_navegacao` sem `indice_pico`.

## Migration Plan

1. **Fase 1 (Escopo desta change em `aresta_db` + submódulo `aresta_api`):**
   - Atualizar `croqui.proto` e `indice.proto` em `aresta_api`, regenerar bindings Python/stubs Mypy e ajustar `proto_validacao_test.py`.
   - Implementar a validação de `ultima_migracao` em `GerenciadorDiario` e a migração `0007_unificar_pico_em_croqui.py` (`AFETA_VERSAO_SERVING = False`) sob TDD com 100% de cobertura.
   - Refatorar compilador (`sintetizar_retrocompatibilidade_pico_v4`), catálogo SQLite, malha rodoviária, geoespacial, coleta de betas, serving, Editor Desktop, MCP, skills e testes de contrato.
   - Executar a migração `0007` e `scripts/deploy_generated.py` sobre os 43 croquis de `database/`, regerando `generated/` com validação integral da suíte Pytest, Mypy e Ruff.
2. **Fase 2 (Repositório `../aresta_app`, desacoplada):**
   - Atualizar submódulo `aresta_api`, adaptar telas/ViewModels para lerem a raiz de `Croqui` (mantendo `kDataVersion = 4`) e ajustar `NormalizadorCroqui` para promover eventual cache offline pré-dual-write em RAM seguido de `croqui.picos.clear()`.
3. **Fase 3 (Limpeza pós-adoção da release mobile, ainda em `v4`):**
   - Após `hard_min_version` atingir a release da Fase 2, remover `message Pico` e `sintetizar_retrocompatibilidade_pico_v4`, declarando `reserved 3, 6; reserved descricao, picos;` em `Croqui` e `reserved 3; reserved descricao;` em `ResumoCroqui`.
