## MODIFIED Requirements

### Requirement: Critérios da Etapa 2 e Etapa 3
A Etapa 2 (`100` pts cada) SHALL avaliar estacionamentos/destinos ($\ge 90\%$, quando `incluir_navegacao=True`), trilhas sem conflitos (quando `incluir_navegacao=True`), `Croqui.paginas.regras` (`conteudo` ou `subpaginas`), extensão/proteções ($\ge 90\%$), traçados vetoriais, destaques, descrições ($\ge 50\%$), capas ($\ge 90\%$), betas (`+50`/`+25`/`+25`) e traduções nos 8 idiomas-alvo (quando `incluir_traducoes=True`). A Etapa 3 (`10` pts cada) SHALL avaliar créditos, `paginas.explorar.conteudo`, `paginas.comunidade` (`conteudo` ou `subpaginas`), abertura, parede, família/celular, associação/Pix e revisão. Quando `incluir_navegacao=False` ou `incluir_traducoes=False` no Editor ou no MCP, as tarefas correspondentes MUST ser omitidas do resultado (ajustando `nota_qualidade`, `nota_maxima`, totais da Etapa 2, estado `concluida` e alterando o título da Etapa 2 para `"Etapa 2: Qualidade e Segurança"` quando `incluir_navegacao=False`), enquanto `scripts/deploy_generated.py` continua executando a avaliação padrão completa.

#### Scenario: Avaliação completa das Etapas 2 e 3
- **WHEN** um croqui preenche o grafo de navegação do croqui (estacionamentos, destinos de setores conectados e trilhas sem conflitos), regras em `paginas.regras`, fichas técnicas de vias, vídeos de beta sem pendências de curadoria, créditos, apresentação base em `paginas.explorar.conteudo`, conteúdo/páginas de comunidade em `paginas.comunidade` e conquistadores
- **THEN** cada critério das Etapas 2 e 3 SHALL somar até `100` e `10` pontos respectivamente à `nota_qualidade` total.

#### Scenario: Detecção de conflitos de waypoints ou setores desconectados na Etapa 2
- **WHEN** `Croqui.mapa_navegacao` possui waypoints com conflito de texto aberto ou setores com destino desconectado de qualquer `Estacionamento` (com `incluir_navegacao=True`)
- **THEN** a tarefa de trilhas e conectividade de navegação da Etapa 2 (`100` pontos) SHALL constar como pendente e exibir ação rápida direcionada para `"page:navegacao"`.

#### Scenario: Detecção de betas pendentes em curadoria_betas na Etapa 2
- **WHEN** um croqui possui vídeos de beta aprovados nas escaladas, mas ainda possui candidatos pendentes em `curadoria_betas`
- **THEN** a tarefa `"Vídeos de beta e curadoria em dia"` na Etapa 2 (`100` pontos) SHALL conceder `50` pontos quando houver candidatos em `betas_nao_scorados` e `betas_nao_revisados`, `75` pontos quando restar apenas uma das filas pendentes (como candidatos na faixa amarela `30..79` aguardando revisão humana), e `100` pontos (`concluida = true`) apenas quando ambas as filas estiverem vazias, mantendo a ação rápida `"Revisar betas pendentes"` apontando para `"page:betas"` enquanto não concluída.

#### Scenario: Pontuação de páginas canônicas de Regras, Capa e Comunidade
- **WHEN** um croqui possui conteúdo base ou subpágina não vazia em `paginas.regras`, conteúdo base não vazio em `paginas.explorar.conteudo` e conteúdo base ou subpágina não vazia em `paginas.comunidade`
- **THEN** `etapa2_pagina_regras` SHALL conceder `100` pontos na Etapa 2, `etapa3_capa_explorar` SHALL conceder `10` pontos na Etapa 3 e `etapa3_paginas_comunidade` SHALL conceder `10` pontos na Etapa 3
- **AND** quando qualquer uma delas estiver ausente, o motor SHALL retornar pendência acionável referenciando `aresta_criar_pagina_croqui` e ação rápida apontando diretamente para os nós editáveis `page:dados/node:root/node:Croqui/node:regras`, `page:dados/node:root/node:Croqui/node:explorar/campo:conteudo` e `page:dados/node:root/node:Croqui/node:comunidade`.

#### Scenario: Omissão coerente de tarefas de navegação e traduções quando desabilitadas no Editor
- **WHEN** o Painel de Qualidade do Editor ou `aresta_avaliar_qualidade` avalia um croqui com `incluir_navegacao=False` e `incluir_traducoes=False`
- **THEN** as tarefas `etapa2_coordenadas_setores`, `etapa2_trilhas_aproximacao` e `etapa2_traducoes_croqui` MUST não constar na Etapa 2
- **AND** `nota_qualidade`, `nota_maxima`, o placar da Etapa 2 (`total_tarefas` e `pontos_maximos`), o estado `concluida` da Etapa 2 (e a cascata de expansão do Painel) MUST refletir exatamente as tarefas visíveis, com o título da Etapa 2 exibindo `"Etapa 2: Qualidade e Segurança"`
