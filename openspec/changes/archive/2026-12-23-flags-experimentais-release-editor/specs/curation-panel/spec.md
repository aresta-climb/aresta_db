## MODIFIED Requirements

### Requirement: Paginação por Seção e Busca Textual Instantânea na Curadoria de Betas
O sistema SHALL fornecer na barra superior da aba **Betas** um campo de busca textual instantânea (insensível a caixa e acentuação) que filtra simultaneamente as 4 seções de curadoria, SHALL paginar cada seção em lotes de até `50` cards por página mantendo cada operação na thread principal abaixo de `8 ms` sem sobreposição geométrica, e SHALL exibir integralmente com quebra de linha (`wordWrap`) e destaque visual claro a justificativa da LLM (`llm_reasoning`) nos cards da seção **`2. Betas Não Revisados - Avaliados pelo LLM`**.

#### Scenario: Paginação automática de grandes volumes sem sobreposição visual nem travamento
- **WHEN** uma seção de curadoria (como `4. Betas Rejeitados` expandida com `9.000+` itens) possui mais itens filtrados do que o tamanho da página (`50` por padrão)
- **THEN** a seção MUST instanciar `CardBetaCuradoria` exclusivamente para a fatia da página corrente (ex.: itens `1` a `50`), mantendo todos os cards com altura mínima de `112 px` e crescimento dinâmico sem sobreposição geométrica entre cards adjacentes, concluindo a renderização na thread principal em menos de `8 ms`.
- **THEN** a seção MUST exibir uma barra de paginação com os botões **"◀ Anterior"** e **"Próxima ▶"** e o indicador **"Mostrando X–Y de N (Página P de T)"**, habilitando **"◀ Anterior"** apenas quando `P > 1` e **"Próxima ▶"** apenas quando `P < T`.
- **THEN** quando uma seção possuir quantidade de itens filtrados menor ou igual ao tamanho da página, sua barra de paginação MUST permanecer oculta.
- **THEN** caso a aprovação, rejeição ou restauração esvazie a última página corrente (`P > 1`), a seção MUST recuar automaticamente para a última página válida disponível.

#### Scenario: Exibição integral e destacada da justificativa da LLM no card de avaliados
- **WHEN** a seção `2. Betas Não Revisados - Avaliados pelo LLM` renderiza um candidato contendo `resultado_llm.llm_reasoning` longo e `snippets`
- **THEN** o `CardBetaCuradoria` MUST adaptar sua altura dinamicamente (sem `setFixedHeight(112)` rígido) com `wordWrap=True` nos rótulos de justificativa, título e trechos
- **AND** o rótulo de justificativa MUST destacar visualmente o motivo da nota atribuída pela LLM (com prefixo claro de justificativa), permanecendo integralmente legível sem corte vertical ou horizontal no card.

#### Scenario: Filtragem textual insensível a acentos e caixa nas 4 seções
- **WHEN** o curador digita um termo no campo de busca da barra superior da aba **Betas**
- **THEN** o painel MUST filtrar simultaneamente as 4 seções mantendo apenas os itens cujo título, URL, rótulo da fonte, nome da escalada, nome do setor, justificativa da LLM ou snippets contenham o termo normalizado (ignorando acentuação e capitalização), reposicionando cada seção na página `1`.
- **THEN** enquanto houver texto de busca não vazio, o cabeçalho de cada seção MUST exibir a contagem no formato `"(<filtrados> de <total>)"` e, ao limpar a busca, MUST restaurar o formato `"(<total>)"`.

#### Scenario: Coerência das ações em lote da seção Betas Não Revisados com o filtro ativo e múltiplas páginas
- **WHEN** a seção `2. Betas Não Revisados` contém candidatos distribuídos em múltiplas páginas ou filtrados pelo campo de busca textual e combo de escalada
- **THEN** os contadores e cliques nos botões **"✅ Aprovar >= X%"** e **"❌ Rejeitar < X%"** MUST considerar e processar em um único comando Undo/Redo (`CmdMacro`) todos os candidatos filtrados da seção `2. Betas Não Revisados` (em todas as páginas filtradas), sem afetar candidatos de `betas_nao_revisados` que não correspondam ao filtro textual e de escalada ativos.

### Requirement: Disparo Direto de Avaliação de Betas no Painel do Agente Embutido
A seção `1. Betas Não Scorados` do `PainelCuradoriaBetas` MUST disponibilizar o botão **"✨ Avaliar Betas com IA"** quando houver candidatos pendentes e a integração ACP estiver habilitada (`acp=True`), abrindo o `PainelAgenteIa` e enviando o prompt contextualizado da skill `avaliar_betas_croqui` (ou o convite de conexão se desconectado), preservando a curadoria manual e os atalhos MCP externos; quando `acp=False` (padrão), esse botão MUST permanecer oculto.

#### Scenario: Avaliação de betas despachada diretamente no chat embutido
- **WHEN** há candidatos em `betas_nao_scorados`, `acp=True`, existe um agente ACP conectado e o usuário clica em **"✨ Avaliar Betas com IA"**
- **THEN** o Editor exibe o `PainelAgenteIa` (caso esteja oculto) e envia automaticamente o prompt gerado por `gerar_prompt_mcp_avaliacao_betas` para a sessão ativa do croqui, permitindo acompanhar a pontuação ao vivo

#### Scenario: Clique sem agente ACP conectado abre convite de conexão
- **WHEN** `acp=True` e o usuário clica em **"✨ Avaliar Betas com IA"** sem agente ACP conectado
- **THEN** o Editor abre o `PainelAgenteIa` exibindo o estado de convite e guia de conexão sem travar a interface e preservando a revisão manual 1 a 1

#### Scenario: Botão de avaliação via ACP oculto quando ACP está desabilitado
- **WHEN** o `PainelCuradoria` opera com `acp=False` (sem callback ACP habilitado)
- **THEN** o botão **"✨ Avaliar Betas com IA"** MUST permanecer oculto no banner da seção `1. Betas Não Scorados`, mantendo visíveis apenas **"🔌 Conectar Agente (MCP)..."** e **"📋 Copiar Prompt MCP"**
