# Especificação: Traduções Offline-First de Croquis (`traducoes-croquis`)

## Purpose

Define o formato canônico de sidecars de tradução (`database/<croqui_id>/i18n/<locale>.yaml`), o ciclo de vida de UIDs permanentes para entidades traduzíveis, a compilação determinística em pacotes binários leves (`traducoes/<locale>.binarypb`), a aba de Traduções no Editor Desktop, o critério de qualidade e as ferramentas MCP da PEA-0023.

## Requirements

### Requirement: Extração canônica de campos traduzíveis e hash determinístico
O sistema SHALL extrair deterministicamente todos os campos textuais não vazios da matriz canônica da PEA-0023 (`Croqui`, `PaginaTexto`, `Grupo`, `Setor`, `Escalada` e enfiadas, `PontoDeInteresse.texto_visivel`, `Estacionamento`, `TrechoNavegacao.nome`, `MarcoNavegacao` e `Patrocinador.mensagem`), preservando nomes próprios sem tradução e calculando `hash_origem` de 16 caracteres hexadecimais sobre o texto bruto pré-`aplicar_tabela_nas_imagens`.

#### Scenario: Extração completa preservando nomes próprios e hash pré-tabela
- **WHEN** um croqui contém resumo, páginas Markdown com imagens `![legenda](imagens/foto.webp)` em `regras`/`explorar`/`comunidade` (base e subpáginas), grupos, setores, vias com enfiadas, POI com `texto_visivel` e `rotulo`, estacionamento, trecho, marco de navegação e patrocinador
- **THEN** a extração inclui exatamente os campos traduzíveis não vazios indexados por `(uid, campo)`, exclui nomes próprios/rótulos/URLs e calcula o mesmo `hash_origem` sobre o Markdown bruto independentemente de `\r\n` ou `\n`

### Requirement: Migração 0010 e ciclo de vida contínuo de UIDs permanentes
A migração `0010_idioma_original_e_uids_traducao.py` (`MIGRATION_ID = 10`, `AFETA_VERSAO_SERVING = False`) SHALL preencher `idioma_original: pt-BR` (BCP 47) em croquis sem idioma definido ou com código legado `pt`, gerar `uid` NanoID 14c Base62 único para `Patrocinador`, `Estacionamento`, `TrechoNavegacao` e `MarcoNavegacao` de forma idempotente, e o Editor/pipeline SHALL gerar, indexar, sanear e auditar UIDs dessas 4 entidades em toda criação ou edição posterior.

#### Scenario: Migração idempotente e preservação de idioma já definido
- **WHEN** a migração `0010` é aplicada duas vezes sobre um croqui sem `idioma_original` (e outro com `idioma_original: fr`) contendo entidades de navegação e patrocinador sem `uid`
- **THEN** o primeiro recebe `idioma_original: pt-BR`, o segundo preserva `idioma_original: fr`, todos ganham UIDs Base62 de 14 caracteres únicos sem colisão e `ultima_migracao: 10`, e a segunda execução não altera arquivos nem muda `get_db_version()` (`v4`)

#### Scenario: Novas entidades de navegação e patrocinador sempre recebem UID permanente
- **WHEN** um estacionamento, trecho (incluindo divisão/junção ou importação GPX), marco ou patrocinador é criado após a migração `0010`
- **THEN** a entidade recebe automaticamente um `uid` Base62 de 14 caracteres indexado no `CroquiModel`, gravado como primeira chave no YAML e validado por `sanear_uids_croqui` e `auditar_uids_database`

### Requirement: Sidecars YAML por idioma, validação Fail-Fast e compilação
O sistema SHALL armazenar traduções em `database/<croqui_id>/i18n/<locale>.yaml` (SPDX ODbL-1.0) usando tags BCP 47 canônicas (`pt-BR`, `en`, `es`, `fr`, `de`, `it`, `nl`, `ja`, `ar`), validando fail-fast `idioma_original` (qualquer tag BCP 47 válida), negociação hierárquica BCP 47 (impedindo sidecar equivalente ao idioma original), `origem` em `ia`/`humano` e integridade de links/imagens Markdown, aplicando `aplicar_tabela_nas_imagens` ao texto compilado nos campos Markdown compatíveis com `compilar_croqui`. Durante saneamento e compilação, entradas órfãs cujo `(uid, campo)` não exista mais no croqui SHALL ser podadas automaticamente sem falhar o build.

#### Scenario: Validador bloqueia alteração acidental de imagem ou URL pela IA
- **WHEN** uma tradução Markdown altera ou omite um caminho `imagens/mapa.webp` ou uma URL `https://...` presente no texto original
- **THEN** o validador de integridade Markdown levanta `ErroValidacaoTraducao` explicitamente, reporta ao Sentry no build e impede a persistência ou compilação

#### Scenario: Compilação gera pacote binário leve com legendas preservadas e diff de PR limpo
- **WHEN** um sidecar `i18n/ja.yaml` possui uma entrada em dia (`origem: humano`) com imagem Markdown e outra desatualizada (`origem: ia`)
- **THEN** a compilação gera `traducoes/ja.binarypb` com `desatualizada=False` (`OrigemTraducao.HUMANO`) e legenda convertida por `aplicar_tabela_nas_imagens`, `desatualizada=True` (`OrigemTraducao.IA`), registra o arquivo em `Croqui.arquivos_externos` e `arquivos_serving.yaml`, e o diff/resumo de PR exibe traduções em seção própria sem tratá-las como `DiffImagem`

#### Scenario: Chaves órfãs em sidecars são podadas automaticamente no saneamento e na compilação
- **WHEN** um sidecar `i18n/en.yaml` referencia um `(uid, campo)` inexistente no croqui durante `corrigir_database` ou compilação de pacotes de tradução
- **THEN** `corrigir_database` remove as entradas órfãs dos arquivos `i18n/*.yaml` (removendo o arquivo e o diretório `i18n/` caso fiquem vazios) de forma idempotente e sem falhar o build
- **AND** a compilação ignora eventuais chaves órfãs remanescentes ao montar `PacoteTraducaoCroqui` (omitindo e removendo `.binarypb` para idiomas que fiquem vazios), enquanto `diagnosticar_traducoes_croqui` continua ignorando órfãos no denominador e reportando-os separadamente

### Requirement: Corte limpo de ResumoCroqui.resumo e ResumoCroqui.descricao no índice
O pipeline de compilação (`deploy_generated.py` e `preparar_submissao_lib.py`) SHALL deixar de popular `ResumoCroqui.resumo` e `ResumoCroqui.descricao` ao construir `indice.binarypb` e `indice.yaml`, removendo `sintetizar_retrocompatibilidade_resumo_v4`, propagando `db_dir` em `passo_c_gerar_indice` e incluindo `pasta_anexos` e `pasta_traducoes` em `tamanho_download_bytes`.

#### Scenario: Índice compilado sem campos removidos e com tamanho incluindo traduções
- **WHEN** `deploy_generated.py` compila um croqui com pacotes `traducoes/*.binarypb` usando um diretório de banco temporário
- **THEN** `indice.binarypb` não popula `resumo`/`descricao`, `nota_qualidade` é calculada a partir do `db_dir` informado, `tamanho_download_bytes` soma `traducoes/` e `anexos/`, e o teste AST bloqueia novas referências a `ResumoCroqui.resumo` ou `ResumoCroqui.descricao`

### Requirement: Tarefa proporcional de traduções no Painel de Qualidade sem bloquear UI
O motor `avaliador_nota_qualidade.py` SHALL registrar `etapa2_traducoes_croqui` (Etapa 2, `100` pts, `meta_proporcao = 1.0`, `autonomia_ia = "autonoma"`, `skills_recomendadas = ("traduzir_croqui",)`), avaliando a partir do buffer em memória na GUI (sem I/O na UI thread) e do disco no CLI/deploy, com ação rápida direcionada ao primeiro idioma pendente (`page:traducoes/<idioma_pendente>`) e coluna correspondente em `medir_saude_croquis.py`.

#### Scenario: Pontuação proporcional reativa em memória na GUI
- **WHEN** um croqui com 2 campos traduzíveis (16 pares nos 8 idiomas-alvo) tem 8 pares atualizados no buffer em memória do `CroquiModel` (2 desatualizados e 6 faltando)
- **THEN** `etapa2_traducoes_croqui` pontua `50/100` sem ler o disco na UI thread, atualiza imediatamente o `WidgetPainelQualidade` via sinal `traducoes_alteradas` e eleva `nota_maxima` do catálogo para `9080`
- **AND** quando houver idiomas pendentes, o botão `"Abrir traduções"` aponta para `page:traducoes/<primeiro_idioma_pendente>` e desaparece quando `concluida = True`

### Requirement: Buffer transacional, ComandoEditor e aba Traduções no Editor Desktop
O Editor Desktop SHALL manter traduções em memória no `CroquiModel` (carregadas/persistidas em background), executar edições via `ComandoEditor` serializável com `mergeWith`, podar órfãos/conflitos reversivelmente e prover a aba `page:traducoes` com edição sem botão de salvar, busca, próximo pendente, aprovação humana, progresso por idioma, RTL, navegação `page:traducoes/<idioma>/<uid>/<campo>` e banner ACP/MCP para traduzir todos os idiomas pendentes dentro do orçamento de UI.

#### Scenario: Edição, Undo/Redo, recuperação de diário e Descartar alterações
- **WHEN** o usuário digita na caixa de tradução da aba `page:traducoes`, navega para outro item/aba, aciona Desfazer/Refazer (`Ctrl+Z`/`Ctrl+Y`), salva (`Ctrl+S`) ou fecha descartando alterações (`Discard`)
- **THEN** digitações contínuas na mesma sessão de foco coalescem em um único `ComandoSalvarTraducao` (`origem: humano`) serializável no `GerenciadorDiario`, nenhuma tecla válida é perdida ao trocar de campo/aba ou fechar a janela, `i18n/<locale>.yaml` nunca é escrito na thread principal nem corrompe `Discard`, e a persistência ocorre em segundo plano no salvamento

#### Scenario: Remoção de entidade poda traduções órfãs com Undo/Redo e preserva traduções em migrações
- **WHEN** o usuário remove uma entidade traduzível (ou subárvore como setor, grupo, escalada, enfiada, POI, estacionamento, trecho, marco, patrocinador ou subpágina) via comando de histórico do Editor
- **THEN** o comando remove atomicamente as traduções pertencentes aos UIDs órfãos do buffer em memória em todos os idiomas no `redo()`, restaura todas elas no `undo()` e serializa/deserializa esse snapshot no `GerenciadorDiario`
- **AND** quando uma entidade é movida entre pais (`migrar_setor`, `migrar_escalada`, `migrar_pagina`) ou um campo textual tem seu texto limpo temporariamente, suas traduções em memória permanecem preservadas

#### Scenario: Aprovação de revisão humana, rascunho Markdown inválido, busca, próximo pendente e RTL completo
- **WHEN** o usuário filtra ou busca campos na aba `page:traducoes`, inspeciona um item `ia` ou `desatualizada`, aciona "Aprovar revisão humana", aciona "Próximo pendente", edita um campo Markdown quebrado ou abre um idioma RTL (`ar`)
- **THEN** o seletor de idioma exibe progresso por idioma (`atualizados/total`), itens desatualizados exibem `origem_anterior`, "Aprovar revisão humana" promove entradas válidas para `origem: humano` sem mesclar com digitações anteriores, rascunhos Markdown inválidos exibem erro inline sem gravar comando corrompido (pedindo confirmação antes de descartar ao trocar de item/idioma/filtro), "Próximo pendente" avança para o próximo campo `faltando` ou `desatualizada`, e `ar` aplica direção RTL tanto no editor quanto no preview Markdown com `baseUrl` local para imagens

#### Scenario: Banner de tradução assistida por IA (ACP e MCP externo) e foco exato por campo
- **WHEN** o croqui possui traduções pendentes e o usuário abre a aba `page:traducoes` ou navega via URI `page:traducoes/<idioma>/<uid>/<campo>`
- **THEN** `aplicar_contexto` seleciona o idioma e posiciona exatamente o item `(uid, campo)` (limpando filtro/busca se necessário), o banner contextual exibe `"✨ Traduzir pendentes com IA"` (despachando prompt cobrindo todos os idiomas pendentes via ACP quando `--habilitar-acp` estiver ativo), `"🔌 Conectar Agente (MCP)..."` (quando ACP não estiver ativo) e `"📋 Copiar Prompt MCP"` (copiando o prompt linkado à skill `traduzir_croqui` para a área de transferência)

### Requirement: Idioma original explícito em croquis novos e troca reversível sem conflito
A criação de novos croquis experimentais SHALL declarar `idioma_original: pt-BR` no `croqui.yaml`, o seletor de `Croqui.idioma_original` na aba Dados SHALL exibir estado não informado quando ausente no Protobuf, e a alteração de `idioma_original` para um idioma com sidecar existente SHALL exigir confirmação na GUI e podar reversivelmente o sidecar conflitante em memória via comando de histórico.

#### Scenario: Croqui criado do zero salva e compila traduções sem erro de idioma original ausente
- **WHEN** um novo croqui é criado pelo Editor, recebe um campo textual traduzível, tem uma tradução editada na aba `page:traducoes` e é salvo
- **THEN** o `croqui.yaml` inicial já contém `idioma_original: pt-BR`, o salvamento persiste `i18n/<locale>.yaml` em background sem erro e gera o pacote compilado em `compilado/traducoes/<locale>.binarypb`

#### Scenario: Campo idioma_original ausente no Protobuf exibe placeholder honesto na aba Dados
- **WHEN** a aba Dados abre um croqui em memória sem `idioma_original` definido no Protobuf
- **THEN** o seletor de `idioma_original` mantém índice `-1` exibindo placeholder `"Não informado"` em vez de simular visualmente `PT · Português`

#### Scenario: Alterar idioma_original com sidecar conflitante confirma na UI e permite Undo/Redo completo
- **WHEN** o croqui com `idioma_original: pt-BR` possui traduções em memória para `en` e o usuário altera `idioma_original` para `en`
- **THEN** na aba Dados é exibida confirmação modal antes da troca (restaurando `pt-BR` se cancelada) e, ao confirmar (ou via MCP), o `CmdAlterarCampo` remove reversivelmente o sidecar `en` da memória no `redo()`, restaura integralmente no `undo()` e serializa o snapshot no diário sem falhar a compilação subsequente

### Requirement: Ciclo de vida consistente de `compilado/traducoes/` em croquis experimentais
A recompilação de croquis experimentais SHALL preservar e atualizar `compilado/traducoes/*.binarypb` durante a descompactação e compactação de artefatos, removendo `compilado/traducoes/` quando o croqui não possuir mais pacotes de tradução compilados.

#### Scenario: Recompilações sucessivas atualizam e limpam `compilado/traducoes/` sem artefatos órfãos
- **WHEN** um croqui experimental é compilado com traduções em `en` e `ar`, depois tem `ar` removido e é recompilado, e em seguida tem `en` removido e é recompilado novamente
- **THEN** a primeira compilação expõe `compilado/traducoes/en.binarypb` e `ar.binarypb`, a segunda mantém apenas `en.binarypb` removendo `ar.binarypb`, e a terceira remove completamente o diretório `compilado/traducoes/`

### Requirement: Ferramentas MCP para listagem e gravação segura de traduções
O `ServidorMCP` SHALL expor `aresta_listar_traducoes_pendentes` (com filtros opcionais `idioma`, `status`, `uid`, `campo` e `limite`), `aresta_salvar_traducoes_croqui` e a skill empacotada `traduzir_croqui` em `SKILLS_DOMINIO_CROQUI`, expondo `traducao_anterior`/`origem_anterior` em desatualizadas e gravando lotes no buffer em memória via `ComandoSalvarLoteTraducoes` após validar Markdown e `hash_origem`.

#### Scenario: Atualização via MCP preserva referência humana prévia e integra com histórico
- **WHEN** o texto original de uma regra revisada anteriormente por humano (`origem: humano`) é alterado e o agente invoca `aresta_listar_traducoes_pendentes` seguido de `aresta_salvar_traducoes_croqui(..., origem="ia")`
- **THEN** a listagem expõe `status: "desatualizada"` com `traducao_anterior` e `origem_anterior: "humano"`, a gravação valida links/imagens Markdown e empilha um único `ComandoSalvarLoteTraducoes` serializável no diário com `origem: ia` e o novo `hash_origem`, persistindo no disco apenas ao salvar (`aresta_salvar`)

#### Scenario: Filtragem enxuta por UID e campo em aresta_listar_traducoes_pendentes e leitura da skill traduzir_croqui
- **WHEN** o agente chama `aresta_listar_traducoes_pendentes` informando `uid` e `campo` (e opcionalmente lê `aresta_ler_skill(nome_skill="traduzir_croqui")`)
- **THEN** o servidor retorna exclusivamente os itens daquele par `(uid, campo)` nos idiomas-alvo aplicáveis sem inflar o payload com os demais campos do croqui, e `traduzir_croqui` está listada em `SKILLS_DOMINIO_CROQUI` e empacotada no Editor

### Requirement: Conferência inline de traduções com Popover clicável no Editor de Dados
O `WidgetEditorDados` SHALL exibir no cabeçalho de cada `CardCampo` traduzível preenchido uma pílula reativa `BotaoTraducoesInline` calculada em `O(8)` em memória (sem I/O) que, ao clicar, abre `PopoverTraducoesInline` com os 8 idiomas-alvo (status, prévia e RTL em `ar`), salto para `page:traducoes/<idioma>/<uid>/<campo>` e ações de tradução via ACP ou cópia de prompt MCP.

#### Scenario: Pílula inline e popover refletem estado em memória e navegam para o campo na aba Traduções
- **WHEN** um campo traduzível (como `Croqui.resumo`, `SecaoPaginas.conteudo` ou `ViaEsportiva.descricao`) possui texto preenchido no `WidgetEditorDados` e o usuário clica na pílula `🌐` ao lado do rótulo
- **THEN** a pílula exibe a contagem reativa de idiomas atualizados/desatualizados sem I/O de disco (ocultando-se quando o campo está vazio), o popover exibe os 8 idiomas-alvo com status e direção RTL em `ar`, clicar em um idioma dispara foco para `page:traducoes/<idioma>/<uid>/<campo>` e os botões do rodapé permitem acionar `"✨ Traduzir este campo com IA"` (quando `--habilitar-acp` ativo) ou `"📋 Copiar Prompt MCP"`

### Requirement: Derivação canônica do catálogo de idiomas e direção RTL a partir de `aresta_api`
O módulo `editor/core/traducoes_croqui.py` SHALL derivar `IDIOMAS_SUPORTADOS`, `NOMES_AUTONIMOS_IDIOMAS`, `IDIOMA_ORIGINAL_PADRAO` e `idioma_eh_rtl(idioma)` diretamente de `CATALOGO_IDIOMAS_OFICIAIS_ARESTA` (`aresta_api`), garantindo paridade 1:1 testada e eliminando literais duplicados nas superfícies de tradução.

#### Scenario: Paridade 1:1 entre `traducoes_croqui.py` e `CATALOGO_IDIOMAS_OFICIAIS_ARESTA`
- **GIVEN** o catálogo oficial compilado `CATALOGO_IDIOMAS_OFICIAIS_ARESTA` em `aresta_api.openapi.generated.python.idiomas_oficiais`
- **WHEN** `editor/core/traducoes_croqui.py` é importado
- **THEN** `IDIOMAS_SUPORTADOS` corresponde exatamente à tupla de `codigo_bcp47` na ordem canônica (`pt-BR`, `en`, `es`, `fr`, `de`, `it`, `nl`, `ja`, `ar`), `NOMES_AUTONIMOS_IDIOMAS` mapeia cada `codigo_bcp47` ao respectivo `nome_autonimo`, `IDIOMA_ORIGINAL_PADRAO` equivale ao `codigo_bcp47` do idioma base `pt` (`"pt-BR"`) e `idioma_eh_rtl(codigo)` retorna `True` exatamente para os idiomas marcados com `eh_rtl=True` (incluindo variantes regionais como `"ar-SA"` e `"ar_EG"`) e `False` para LTR ou entradas vazias/inválidas

#### Scenario: Superfícies de tradução e resumo de PR consultam `idioma_eh_rtl`
- **GIVEN** uma prévia/editor de tradução em `botao_traducoes_inline.py` e `widget_editor_traducoes.py`, ou um diff de tradução em `serving/renderizador_resumo_pr_lib.py`
- **WHEN** o idioma exibido é RTL (`ar`) ou LTR (`en`, `ja`)
- **THEN** as views Qt delegam a detecção a `idioma_eh_rtl(idioma)` para alternar entre `Qt.LayoutDirection.RightToLeft` e `Qt.LayoutDirection.LeftToRight`, e `renderizador_resumo_pr_lib.py` compõe `idioma_eh_rtl(idioma)` com os códigos RTL não oficiais (`he`, `fa`, `ur`)
