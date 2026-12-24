# curation-panel Specification

## Purpose
Define a interface gráfica PySide6 de revisão e curadoria 1 a 1 de betas (`PainelCuradoria`), o Wizard assíncrono de coleta em background (`DialogoColetarBetas` / `WorkerColetaBetas`) e a persistência via comandos do histórico (`CroquiController`).

## Requirements

### Requirement: Interface PySide6 de Curadoria
O sistema SHALL disponibilizar a aba **Betas** (`PainelCuradoriaBetas`) na `JanelaPrincipal` com 4 seções Expando (`▼` / `▶`: `betas_nao_scorados`, `betas_nao_revisados`, `betas` e `betas_rejeitados`), ações em lote por score apenas em `betas_nao_revisados`, banner enxuto com prompt MCP contextualizado copiado por botão em `betas_nao_scorados` e uma janela independente não-modal **"Coletar Betas..."** em background (`< 8ms` na UI thread) vinculada à sessão do croqui e preservando o scroll vertical.

#### Scenario: Apresentação da lista de vídeos e imagens
- **WHEN** o curador abre a aba **Betas** no Editor Desktop
- **THEN** o painel MUST exibir as 4 seções utilizando cabeçalhos Expando clicáveis (`▼` quando expandido, `▶` quando recolhido, sem checkboxes de `QGroupBox`) na seguinte ordem:
  1. **1. Betas Não Scorados (`betas_nao_scorados`)**: candidatos recém-coletados aguardando avaliação da IA, acompanhados (exclusivamente quando houver ao menos 1 candidato não scorado visível) de um banner conciso em 2 passos legíveis (Passo 1 orientando a conectar o agente ao servidor MCP `editor-aresta` pelo botão **"🔌 Conectar Agente (MCP)..."**, e Passo 2 orientando a clicar em **"📋 Copiar Prompt MCP"** e colar no agente), sem renderizar o texto bruto do prompt MCP dentro do banner. O botão **"📋 Copiar Prompt MCP"** MUST copiar para a área de transferência o prompt completo contextualizado com o servidor MCP `editor-aresta`, orientação para carregar a skill via `aresta_ler_skill(nome_skill="avaliar_betas_croqui")` quando fora do repositório local e instrução explícita de passar `id_croqui` do croqui ativo em todas as chamadas, exibindo confirmação visual `"✅ Copiado para a área de transferência!"`. Quando não houver candidatos em `betas_nao_scorados`, o banner de instruções MCP MUST ficar oculto.
  2. **2. Betas Não Revisados (`betas_nao_revisados`)**: candidatos já avaliados pela IA, ordenados de forma decrescente por `llm_confidence_score` e exibindo a justificativa `llm_reasoning`, os `snippets` e uma barra de ações em lote por limiar de confiança.
  3. **3. Betas Aprovados (`betas`)**: mídias já aprovadas na escalada, permitindo rejeição/remoção.
  4. **4. Betas Rejeitados (`betas_rejeitados`)**: mídias descartadas manualmente na curadoria (ou via remoção explícita), iniciando **recolhida (`▶`) por padrão** e instanciando seus cards sob demanda (*lazy*) apenas quando o usuário expandir a seção, exibindo fallback visual instantâneo por fonte sem realizar requisições HTTP de thumbnail.
- **THEN** cada card de mídia (`CardBetaCuradoria`) MUST exibir em destaque no topo um cabeçalho/badge identificando a **Via** e o **Setor** (`🧗 Via: <nome_escalada> • 📍 <nome_setor>`), além do badge de sua `FonteMidia.Enum`.
- **THEN** na abertura inicial ou ao carregar grandes volumes de candidatos no modo assíncrono, o painel MUST instanciar os cards em fatias (*time-sliced*) sem realizar I/O de disco na thread principal, carregando os thumbnails em background por meio de um pool de 4 worker threads (`MAX_WORKERS_THUMBNAIL = 4`).

#### Scenario: Curadoria estritamente individual (1 a 1) sem ações destrutivas em lote
- **WHEN** o curador revisa os cards nas seções `betas_nao_scorados`, `betas_nao_revisados`, `betas` ou `betas_rejeitados`
- **THEN** cada card MUST fornecer botões individuais de ação (**Aprovar** / **Rejeitar** ou **Restaurar**) e a seção `1. Betas Não Scorados` NÃO MUST fornecer botões de aprovação ou rejeição em massa.
- **THEN** exclusivamente na seção `2. Betas Não Revisados` (candidatos já avaliados pela LLM), a interface MUST fornecer um seletor numérico de limiar de confiança (padrão **`80`%**) acompanhado dos botões **"✅ Aprovar >= 80%"** e **"❌ Rejeitar < 80%"** (atualizando o rótulo conforme o limiar escolhido), que aprovam ou rejeitam em um único comando Undo/Redo (`CmdMacro`) todos os candidatos não revisados visíveis que atendam ao critério de score.
- **THEN** ao clicar em **Aprovar**, **Rejeitar** ou **Restaurar** em um card individual, o painel MUST reconciliar incrementalmente os cards existentes (sem destruir nem recriar os demais cards que não sofreram alteração), preservando a posição vertical do scroll (`verticalScrollBar().value()`) e executando o ciclo completo na UI thread em menos de `8 ms` na média.

#### Scenario: Execução do Wizard "Coletar Betas..." com progresso
- **WHEN** o usuário clica em **"Coletar Betas..."** na aba **Betas**
- **THEN** o Editor MUST abrir (ou trazer para frente, se já aberta para aquele croqui) uma janela top-level não-modal independente com ícone nativo da aplicação, título dinâmico contendo o nome do croqui e faixa de vínculo no topo identificando o croqui com ação para focar a `JanelaPrincipal` dona, mantendo o editor principal totalmente desbloqueado.
- **THEN** no estado inicial de seleção a janela MUST exibir os botões **"Cancelar"**, **"Iniciar Coleta"**, a caixa de seleção `chk_apenas_sem_coleta` (permitindo optar por pular na busca ativa escaladas que já possuam `betas`, `betas_nao_scorados` ou `betas_nao_revisados`, re-crawleando vias com 0 resultados anteriores e preservando `betas_rejeitados` humanos como blocklist) e MUST sincronizar a lista de escaladas disponíveis caso o usuário crie, renomeie ou exclua escaladas no editor antes de iniciar a coleta.
- **THEN** enquanto a coleta estiver em execução, o botão **"Iniciar Coleta"** MUST ficar oculto e apenas o botão **"Cancelar Coleta"** MUST ficar visível.
- **THEN** a cada micro-lote de `10` escaladas concluídas (e ao concluir `100%`), todas as novas URLs válidas drenadas do roteador MUST ser roteadas contra todas as escaladas não-placeholder do croqui e gravadas imediatamente em `betas_nao_scorados` das vias que ainda existirem no modelo (ignorando UIDs excluídos durante a busca) em um grupo de Undo/Redo por lote sem gravar itens auto-filtrados em `betas_rejeitados`, propagando falhas dos extratores de forma explícita (Fail-Fast), disparando `NotificacaoToast` na `JanelaPrincipal` ao concluir ou falhar e exibindo no rodapé exclusivamente o botão **"Fechar"** após o término.

#### Scenario: Execução do Wizard "Coletar Betas..." em background sem travar a UI
- **WHEN** o usuário clica em **"Iniciar Coleta"** na janela **"Coletar Betas..."**
- **THEN** o sistema MUST despachar as queries das escaladas selecionadas concorrentemente em pools daemon separados por tipo de provedor coordenados fora da thread de UI pelo worker em background (`WorkerColetaBetas`), mantendo o loop de eventos e todas as abas da `JanelaPrincipal` livres para edição simultânea e avançando a barra de progresso, o título da janela e a pílula da barra superior à medida que cada escalada termina.
- **THEN** durante cada micro-lote e ao término da inserção no `CroquiController`, tanto o `PainelCuradoriaBetas` quanto o `WidgetPainelQualidade` MUST coalescer as reconstruções visuais (`QTimer.singleShot(0)`) para atualizar a interface em menos de `8 ms` sem congelar.

#### Scenario: Cancelamento cooperativo durante a coleta em background
- **WHEN** o usuário clica em **"Cancelar Coleta"** (ou tenta fechar a janela enquanto `WorkerColetaBetas` está executando)
- **THEN** a janela MUST solicitar confirmação ao usuário antes de interromper a coleta; se confirmado, o coordenador MUST cancelar imediatamente as queries pendentes em todos os pools de provedor, drenar e injetar os resultados residuais ainda não gravados (preservando os micro-lotes já aplicados) e encerrar de forma limpa sem congelar a interface e sem destruir threads Qt ativas mesmo se o aplicativo for fechado antes de conexões lentas de rede expirarem.

### Requirement: Persistência In-Place
O sistema SHALL realizar todas as mutações de coleta, scoring, aprovação, rejeição e adição manual de betas exclusivamente através de comandos empilhados no histórico global (`CroquiController` / `QUndoCommand`), persistindo os `betas` aprovados no frontmatter dos arquivos `.md` dos setores e mantendo `betas_nao_scorados`, `betas_nao_revisados` e `betas_rejeitados` isolados no arquivo `curadoria_betas.yaml` vinculado ao `Croqui`.

#### Scenario: Salvamento de vídeos aprovados
- **WHEN** o croqui é salvo no Editor (`CroquiModel.extrair_arquivos_e_serializar`) após coletas, aprovações ou rejeições na aba **Betas**
- **THEN** apenas os `betas` aprovados MUST ser gravados nas respectivas escaladas dentro dos arquivos `setor_*.md`, sem poluir os setores com metadados de IA ou itens rejeitados.
- **THEN** as listas `betas_nao_scorados`, `betas_nao_revisados` e `betas_rejeitados` indexadas por `escalada_uid` MUST ser gravadas no arquivo YAML puro `curadoria_betas.yaml` referenciado em `croqui.yaml`, sem que `sanear_uids_croqui` injete campos `uid` inválidos e sem quebrar `compilar_croqui`.

#### Scenario: Aprovação e rejeição com suporte a Desfazer/Refazer (Undo/Redo)
- **WHEN** o usuário coleta candidatos, aprova, rejeita ou restaura um item na aba **Betas** e em seguida aciona **Desfazer** (`Ctrl+Z`)
- **THEN** o comando no histórico MUST reverter atomicamente tanto a lista `escalada.betas` no setor quanto as listas em `croqui.curadoria_betas.conteudo` para o estado anterior.

### Requirement: Resumo de Betas e Navegação Direta na Ficha da Escalada (Aba Dados)
O sistema SHALL renderizar na ficha da `Escalada` (aba **Dados**) um componente dedicado para visualização/adição rápida de betas aprovados e um resumo do estado de curadoria daquela escalada com botão **"Abrir na Revisão de Betas"**.

#### Scenario: Navegação da ficha da escalada na aba Dados para a aba Betas
- **WHEN** o usuário visualiza uma `Escalada` na aba **Dados** e clica no botão **"Abrir na Revisão de Betas"**
- **THEN** o Editor MUST alternar para a aba **Betas** (`page:betas`) posicionando/focando diretamente na seção daquela escalada.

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

### Requirement: Alinhamento Visual dos Badges de Score aos Limiares Canônicos de Curadoria
O `CardBetaCuradoria` na aba **Betas** MUST classificar visualmente a cor do badge `Confiança: <score>%` utilizando as mesmas constantes canônicas da triagem automática (`LIMIAR_APROVACAO_AUTO_BETA = 80` e `LIMIAR_REJEICAO_AUTO_BETA = 30`): verde (`LabelScoreAlto`) para `score >= 80`, amarelo (`LabelScoreMedio`) para `30 <= score < 80` e vermelho (`LabelScoreBaixo`) para `score < 30`.

#### Scenario: Renderização dos badges verde, amarelo e vermelho nas fronteiras 80 e 30
- **WHEN** `CardBetaCuradoria` renderiza candidatos com `llm_confidence_score` igual a `80`, `79`, `30` e `29`
- **THEN** o badge MUST aplicar `LabelScoreAlto` (verde) para `80`, `LabelScoreMedio` (amarelo) para `79` e `30`, e `LabelScoreBaixo` (vermelho) para `29`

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
