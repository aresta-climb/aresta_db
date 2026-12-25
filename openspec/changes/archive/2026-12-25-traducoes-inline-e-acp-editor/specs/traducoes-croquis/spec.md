# Delta Specification: `traducoes-croquis`

## MODIFIED Requirements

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

### Requirement: Ferramentas MCP para listagem e gravação segura de traduções
O `ServidorMCP` SHALL expor `aresta_listar_traducoes_pendentes` (com filtros opcionais `idioma`, `status`, `uid`, `campo` e `limite`), `aresta_salvar_traducoes_croqui` e a skill empacotada `traduzir_croqui` em `SKILLS_DOMINIO_CROQUI`, expondo `traducao_anterior`/`origem_anterior` em desatualizadas e gravando lotes no buffer em memória via `ComandoSalvarLoteTraducoes` após validar Markdown e `hash_origem`.

#### Scenario: Atualização via MCP preserva referência humana prévia e integra com histórico
- **WHEN** o texto original de uma regra revisada anteriormente por humano (`origem: humano`) é alterado e o agente invoca `aresta_listar_traducoes_pendentes` seguido de `aresta_salvar_traducoes_croqui(..., origem="ia")`
- **THEN** a listagem expõe `status: "desatualizada"` com `traducao_anterior` e `origem_anterior: "humano"`, a gravação valida links/imagens Markdown e empilha um único `ComandoSalvarLoteTraducoes` serializável no diário com `origem: ia` e o novo `hash_origem`, persistindo no disco apenas ao salvar (`aresta_salvar`)

#### Scenario: Filtragem enxuta por UID e campo em aresta_listar_traducoes_pendentes e leitura da skill traduzir_croqui
- **WHEN** o agente chama `aresta_listar_traducoes_pendentes` informando `uid` e `campo` (e opcionalmente lê `aresta_ler_skill(nome_skill="traduzir_croqui")`)
- **THEN** o servidor retorna exclusivamente os itens daquele par `(uid, campo)` nos idiomas-alvo aplicáveis sem inflar o payload com os demais campos do croqui, e `traduzir_croqui` está listada em `SKILLS_DOMINIO_CROQUI` e empacotada no Editor

## ADDED Requirements

### Requirement: Conferência inline de traduções com Popover clicável no Editor de Dados
O `WidgetEditorDados` SHALL exibir no cabeçalho de cada `CardCampo` traduzível preenchido uma pílula reativa `BotaoTraducoesInline` calculada em `O(8)` em memória (sem I/O) que, ao clicar, abre `PopoverTraducoesInline` com os 8 idiomas-alvo (status, prévia e RTL em `ar`), salto para `page:traducoes/<idioma>/<uid>/<campo>` e ações de tradução via ACP ou cópia de prompt MCP.

#### Scenario: Pílula inline e popover refletem estado em memória e navegam para o campo na aba Traduções
- **WHEN** um campo traduzível (como `Croqui.resumo`, `SecaoPaginas.conteudo` ou `ViaEsportiva.descricao`) possui texto preenchido no `WidgetEditorDados` e o usuário clica na pílula `🌐` ao lado do rótulo
- **THEN** a pílula exibe a contagem reativa de idiomas atualizados/desatualizados sem I/O de disco (ocultando-se quando o campo está vazio), o popover exibe os 8 idiomas-alvo com status e direção RTL em `ar`, clicar em um idioma dispara foco para `page:traducoes/<idioma>/<uid>/<campo>` e os botões do rodapé permitem acionar `"✨ Traduzir este campo com IA"` (quando `--habilitar-acp` ativo) ou `"📋 Copiar Prompt MCP"`
