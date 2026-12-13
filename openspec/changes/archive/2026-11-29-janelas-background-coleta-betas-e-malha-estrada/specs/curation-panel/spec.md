# Spec Delta

## MODIFIED Requirements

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
- **THEN** o sistema MUST despachar as queries das escaladas selecionadas concorrentemente em pools separados por tipo de provedor coordenados fora da thread de UI pela `QThread` (`WorkerColetaBetas`), mantendo o loop de eventos e todas as abas da `JanelaPrincipal` livres para edição simultânea e avançando a barra de progresso, o título da janela e a pílula da barra superior à medida que cada escalada termina.
- **THEN** durante cada micro-lote e ao término da inserção no `CroquiController`, tanto o `PainelCuradoriaBetas` quanto o `WidgetPainelQualidade` MUST coalescer as reconstruções visuais (`QTimer.singleShot(0)`) para atualizar a interface em menos de `8 ms` sem congelar.

#### Scenario: Cancelamento cooperativo durante a coleta em background
- **WHEN** o usuário clica em **"Cancelar Coleta"** (ou tenta fechar a janela enquanto `WorkerColetaBetas` está executando)
- **THEN** a janela MUST solicitar confirmação ao usuário antes de interromper a coleta; se confirmado, o coordenador MUST cancelar imediatamente as queries pendentes em todos os pools de provedor, drenar e injetar os resultados residuais ainda não gravados (preservando os micro-lotes já aplicados) e encerrar sem congelar a interface.
