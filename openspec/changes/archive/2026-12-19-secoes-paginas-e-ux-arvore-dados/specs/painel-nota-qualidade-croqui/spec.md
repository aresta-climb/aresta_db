## MODIFIED Requirements

### Requirement: Critérios da Etapa 1 (Essenciais para Publicação)
O sistema SHALL avaliar na Etapa 1 (`1000` pontos cada), nesta ordem: (1) identidade e capa (`nome`, `cidade`, `estado`, `resumo`, `caminho_thumbnail`), (2) localização e `url_google_maps`, (3) malha de estrada (`VERSAO_ATUAL_MALHA_ESTRADA = 2`, `700` pts se anterior), (4) acesso em `Croqui.paginas.explorar` (`conteudo` ou `subpaginas`), (5) Mapa Geral ($\ge 90\%$), (6) setores com mapa ($\ge 90\%$), (7) escaladas no mapa ($\ge 90\%$) e (8) grau de dificuldade ($\ge 90\%$, incluindo `PROJETO`).

#### Scenario: Grau Projeto contabilizado como grau válido
- **WHEN** uma via ou boulder está classificado com dificuldade `PROJETO`
- **THEN** o avaliador SHALL contabilizar essa escalada como possuindo grau de dificuldade válido na tarefa da Etapa 1.

#### Scenario: Croqui sem picos ou sem escaladas cadastradas
- **WHEN** um croqui ainda não possui pelo menos 1 setor com pelo menos 1 escalada cadastrada
- **THEN** as tarefas dependentes de setores e escaladas da Etapa 1 SHALL retornar `0` pontos e constar como pendentes.

#### Scenario: Mapa de pontos de estrada em versão anterior concede 700 pontos e permanece pendente
- **WHEN** um croqui possui `malha_estrada` sincronizada com `localizacao` e com `duracao_minutos`, mas com `versao < 2`
- **THEN** a tarefa `etapa1_malha_estrada_croqui` SHALL conceder `700` de `1000` pontos (`ganho_potencial = 300`), constar com `concluida = false` e disponibilizar a ação `"Atualizar mapa de pontos"` com URI terminando em `/campo:malha_estrada`.

#### Scenario: Posição da tarefa de mapa de pontos de estrada logo após localização dos picos
- **WHEN** o diagnóstico da Etapa 1 é gerado para o Painel de Qualidade e exportado para o relatório de saúde (`STATUS_CROQUIS.md`)
- **THEN** a tarefa `etapa1_malha_estrada_croqui` SHALL figurar na 3ª posição (`1.3 Malha Estrada`), imediatamente após `etapa1_localizacao_croqui` (`1.2 Localização e Maps`), mantendo as colunas subsequentes numeradas sequencialmente de `1.4` a `1.8`.

#### Scenario: Instruções de chegada e acesso avaliadas sobre Croqui.paginas.explorar
- **WHEN** um croqui não possui conteúdo textual não vazio em `Croqui.paginas.explorar.conteudo` nem nenhuma subpágina textual não vazia em `Croqui.paginas.explorar.subpaginas`
- **THEN** a tarefa `etapa1_instrucoes_acesso` SHALL retornar `0` pontos, constar com `concluida = false` e disponibilizar ação rápida apontando para `page:dados/node:root/node:Croqui/node:explorar` além de listar `aresta_criar_pagina_croqui` entre as ferramentas MCP recomendadas
- **AND** quando `paginas.explorar.conteudo` ou qualquer item em `paginas.explorar.subpaginas` possuir texto Markdown não vazio, `etapa1_instrucoes_acesso` SHALL conceder `1000` pontos.

### Requirement: Critérios da Etapa 2 e Etapa 3
A Etapa 2 (`100` pts cada) SHALL avaliar estacionamentos/destinos ($\ge 90\%$), trilhas sem conflitos, `Croqui.paginas.regras` (`conteudo` ou `subpaginas`), extensão/proteções ($\ge 90\%$), traçados vetoriais, destaques, descrições ($\ge 50\%$), capas ($\ge 90\%$) e betas (`+50`/`+25`/`+25`). A Etapa 3 (`10` pts cada) SHALL avaliar créditos, `paginas.explorar.conteudo`, `paginas.comunidade` (`conteudo` ou `subpaginas`), abertura, parede, família/celular, associação/Pix e revisão.

#### Scenario: Avaliação completa das Etapas 2 e 3
- **WHEN** um croqui preenche o grafo de navegação do croqui (estacionamentos, destinos de setores conectados e trilhas sem conflitos), regras em `paginas.regras`, fichas técnicas de vias, vídeos de beta sem pendências de curadoria, créditos, apresentação base em `paginas.explorar.conteudo`, conteúdo/páginas de comunidade em `paginas.comunidade` e conquistadores
- **THEN** cada critério das Etapas 2 e 3 SHALL somar até `100` e `10` pontos respectivamente à `nota_qualidade` total.

#### Scenario: Detecção de conflitos de waypoints ou setores desconectados na Etapa 2
- **WHEN** `Croqui.mapa_navegacao` possui waypoints com conflito de texto aberto ou setores com destino desconectado de qualquer `Estacionamento`
- **THEN** a tarefa de trilhas e conectividade de navegação da Etapa 2 (`100` pontos) SHALL constar como pendente e exibir ação rápida direcionada para `"page:navegacao"`.

#### Scenario: Detecção de betas pendentes em curadoria_betas na Etapa 2
- **WHEN** um croqui possui vídeos de beta aprovados nas escaladas, mas ainda possui candidatos pendentes em `curadoria_betas`
- **THEN** a tarefa `"Vídeos de beta e curadoria em dia"` na Etapa 2 (`100` pontos) SHALL conceder `50` pontos quando houver candidatos em `betas_nao_scorados` e `betas_nao_revisados`, `75` pontos quando restar apenas uma das filas pendentes (como candidatos na faixa amarela `30..79` aguardando revisão humana), e `100` pontos (`concluida = true`) apenas quando ambas as filas estiverem vazias, mantendo a ação rápida `"Revisar betas pendentes"` apontando para `"page:betas"` enquanto não concluída.

#### Scenario: Pontuação de páginas canônicas de Regras, Capa e Comunidade
- **WHEN** um croqui possui conteúdo base ou subpágina não vazia em `paginas.regras`, conteúdo base não vazio em `paginas.explorar.conteudo` e conteúdo base ou subpágina não vazia em `paginas.comunidade`
- **THEN** `etapa2_pagina_regras` SHALL conceder `100` pontos na Etapa 2, `etapa3_capa_explorar` SHALL conceder `10` pontos na Etapa 3 e `etapa3_paginas_comunidade` SHALL conceder `10` pontos na Etapa 3
- **AND** quando qualquer uma delas estiver ausente, o motor SHALL retornar pendência acionável referenciando `aresta_criar_pagina_croqui` e ação rápida apontando diretamente para os nós editáveis `page:dados/node:root/node:Croqui/node:regras`, `page:dados/node:root/node:Croqui/node:explorar/campo:conteudo` e `page:dados/node:root/node:Croqui/node:comunidade`.
