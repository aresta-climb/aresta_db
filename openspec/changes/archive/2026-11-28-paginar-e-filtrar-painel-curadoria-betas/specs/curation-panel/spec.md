# Spec Delta

## ADDED Requirements

### Requirement: Paginação por Seção e Busca Textual Instantânea na Curadoria de Betas
O sistema SHALL fornecer na barra superior da aba **Betas** um campo de busca textual instantânea (insensível a caixa e acentuação) que filtra simultaneamente as 4 seções de curadoria, e SHALL paginar cada seção em lotes de até `50` cards por página, mantendo cada operação na thread principal abaixo de `8 ms` sem sobreposição geométrica.

#### Scenario: Paginação automática de grandes volumes sem sobreposição visual nem travamento
- **WHEN** uma seção de curadoria (como `4. Betas Rejeitados` expandida com `9.000+` itens) possui mais itens filtrados do que o tamanho da página (`50` por padrão)
- **THEN** a seção MUST instanciar `CardBetaCuradoria` exclusivamente para a fatia da página corrente (ex.: itens `1` a `50`), mantendo todos os cards com sua altura integral (`112 px`) sem sobreposição geométrica entre cards adjacentes e concluindo a renderização na thread principal em menos de `8 ms`.
- **THEN** a seção MUST exibir uma barra de paginação com os botões **"◀ Anterior"** e **"Próxima ▶"** e o indicador **"Mostrando X–Y de N (Página P de T)"**, habilitando **"◀ Anterior"** apenas quando `P > 1` e **"Próxima ▶"** apenas quando `P < T`.
- **THEN** quando uma seção possuir quantidade de itens filtrados menor ou igual ao tamanho da página, sua barra de paginação MUST permanecer oculta.
- **THEN** caso a aprovação, rejeição ou restauração esvazie a última página corrente (`P > 1`), a seção MUST recuar automaticamente para a última página válida disponível.

#### Scenario: Filtragem textual insensível a acentos e caixa nas 4 seções
- **WHEN** o curador digita um termo no campo de busca da barra superior da aba **Betas**
- **THEN** o painel MUST filtrar simultaneamente as 4 seções mantendo apenas os itens cujo título, URL, rótulo da fonte, nome da escalada, nome do setor, justificativa da LLM ou snippets contenham o termo normalizado (ignorando acentuação e capitalização), reposicionando cada seção na página `1`.
- **THEN** enquanto houver texto de busca não vazio, o cabeçalho de cada seção MUST exibir a contagem no formato `"(<filtrados> de <total>)"` e, ao limpar a busca, MUST restaurar o formato `"(<total>)"`.

#### Scenario: Coerência das ações em lote da seção Betas Não Revisados com o filtro ativo e múltiplas páginas
- **WHEN** a seção `2. Betas Não Revisados` contém candidatos distribuídos em múltiplas páginas ou filtrados pelo campo de busca textual e combo de escalada
- **THEN** os contadores e cliques nos botões **"✅ Aprovar >= X%"** e **"❌ Rejeitar < X%"** MUST considerar e processar em um único comando Undo/Redo (`CmdMacro`) todos os candidatos filtrados da seção `2. Betas Não Revisados` (em todas as páginas filtradas), sem afetar candidatos de `betas_nao_revisados` que não correspondam ao filtro textual e de escalada ativos.
