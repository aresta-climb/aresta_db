# Spec Delta

## ADDED Requirements

### Requirement: Catálogo Declarativo Único e Pendências Completas por UID no Avaliador
O avaliador de qualidade MUST manter catálogo declarativo único das tarefas (regras, metas, autonomia de IA, ferramentas MCP e skills), gerar dinamicamente o resumo da escala para eliminar drift e retornar todas as pendências acionáveis por `UID` sem truncamento no motor.

#### Scenario: Sincronização garantida entre motor de qualidade, ferramentas MCP e skills
- **WHEN** o catálogo declarativo do motor de qualidade é inspecionado pelo servidor MCP ou pela suíte de testes
- **THEN** a descrição dinâmica de `aresta_avaliar_qualidade` reflete exatamente a contagem e `nota_maxima` reais do catálogo
- **AND** todas as ferramentas MCP referenciadas existem no catálogo registrado do `ServidorMCP` e todas as skills referenciadas existem em `.agents/skills/`

#### Scenario: Lista integral de pendências por UID no motor com truncamento apenas na View
- **WHEN** um croqui possui `10` escaladas sem grau de dificuldade
- **THEN** `avaliar_nota_qualidade_croqui` SHALL retornar as `10` pendências acionáveis com `uid`, `nome`, `setor_uid`, `alvo_mcp` e `campos_faltantes`
- **AND** o card visual no `WidgetPainelQualidade` SHALL continuar exibindo apenas os primeiros botões rápidos sem poluir a interface

## MODIFIED Requirements

### Requirement: Critérios da Etapa 2 e Etapa 3
O sistema SHALL avaliar na Etapa 2 (`100` pontos cada): estacionamentos/destinos ($\ge 90\%$) em `Croqui.mapa_navegacao`, trilhas conectadas sem conflitos, extensão/proteções ($\ge 90\%$), traçados vetoriais, destaques, descrições ($\ge 50\%$), capas ($\ge 90\%$) e betas em 3 camadas (`+50` mídia aprovada, `+25` sem não scorados, `+25` sem não revisados). Na Etapa 3 (`10` pontos cada), SHALL avaliar créditos, abertura, parede, família/celular, associação/Pix e revisão.

#### Scenario: Avaliação completa das Etapas 2 e 3
- **WHEN** um croqui preenche gradualmente o grafo de navegação do croqui (estacionamentos, destinos de setores conectados e trilhas sem conflitos), fichas técnicas de vias, vídeos de beta sem pendências de curadoria, créditos e conquistadores
- **THEN** cada critério das Etapas 2 e 3 SHALL somar até `100` e `10` pontos respectivamente à `nota_qualidade` total.

#### Scenario: Detecção de conflitos de waypoints ou setores desconectados na Etapa 2
- **WHEN** `Croqui.mapa_navegacao` possui waypoints com conflito de texto aberto ou setores com destino desconectado de qualquer `Estacionamento`
- **THEN** a tarefa de trilhas e conectividade de navegação da Etapa 2 (`100` pontos) SHALL constar como pendente e exibir ação rápida direcionada para `"page:navegacao"`.

#### Scenario: Detecção de betas pendentes em curadoria_betas na Etapa 2
- **WHEN** um croqui possui vídeos de beta aprovados nas escaladas, mas ainda possui candidatos pendentes em `curadoria_betas`
- **THEN** a tarefa `"Vídeos de beta e curadoria em dia"` na Etapa 2 (`100` pontos) SHALL conceder `50` pontos quando houver candidatos em `betas_nao_scorados` e `betas_nao_revisados`, `75` pontos quando restar apenas uma das filas pendentes (como candidatos na faixa amarela `30..79` aguardando revisão humana), e `100` pontos (`concluida = true`) apenas quando ambas as filas estiverem vazias, mantendo a ação rápida `"Revisar betas pendentes"` apontando para `"page:betas"` enquanto não concluída.
