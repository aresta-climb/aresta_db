# painel-nota-qualidade-croqui Specification

## Purpose

Define o motor determinístico de cálculo da `nota_qualidade`, sua persistência no índice compilado (`indice.binarypb`) e o diagnóstico de tarefas de melhoria de croquis em três etapas por ordens de grandeza (`1000`, `100` e `10` pontos) na página primária "Painel" do Editor Aresta.

## Requirements

### Requirement: Escala Aberta em Três Etapas por Ordens de Grandeza
O sistema SHALL calcular a `nota_qualidade` de um croqui somando os pontos obtidos em tarefas distribuídas em três etapas hierárquicas: Etapa 1 (Essenciais para Publicação, `1000` pontos por tarefa), Etapa 2 (Qualidade, Navegação Offline e Segurança, `100` pontos por tarefa) e Etapa 3 (Lapidação, História e Comunidade, `10` pontos por tarefa).

#### Scenario: Cálculo aditivo entre etapas
- **WHEN** um croqui cumpre integralmente 6 tarefas de `1000` pontos da Etapa 1, 3 tarefas de `100` pontos da Etapa 2 e 4 tarefas de `10` pontos da Etapa 3
- **THEN** a `nota_qualidade` total resultante SHALL ser `6340` pontos.

### Requirement: Pontuação Parcial Proporcional com Meta de 90%
Para critérios avaliados sobre uma coleção de entidades com meta de completude de $90\%$, o sistema SHALL conceder pontos proporcionais à razão `proporcao_atual / 0.90` (limitados ao peso máximo da tarefa e arredondados para inteiro) e considerar a tarefa concluída quando a proporção atingir pelo menos $90\%$.

#### Scenario: Cobertura parcial abaixo da meta de 90%
- **WHEN** uma tarefa de peso `1000` pontos e meta de $90\%$ avalia um croqui onde $45\%$ das escaladas cumprem o critério
- **THEN** o sistema SHALL conceder `500` pontos parciais para a tarefa
- **AND** informar que a conclusão da tarefa adicionará `+500` pontos à `nota_qualidade`.

#### Scenario: Cobertura igual ou superior à meta de 90%
- **WHEN** uma tarefa de peso `1000` pontos e meta de $90\%$ avalia um croqui onde $92\%$ das escaladas cumprem o critério
- **THEN** o sistema SHALL conceder a pontuação máxima de `1000` pontos e marcar a tarefa como concluída.

### Requirement: Regra de Aplicabilidade Automática por Estrutura e Modalidade
Quando uma tarefa avaliar um subconjunto específico de entidades (como múltiplos setores para Mapa Geral ou vias encordadas para extensão e proteções) e o croqui possuir zero entidades aplicáveis àquele subconjunto, o sistema SHALL conceder automaticamente $100\%$ dos pontos da tarefa e marcá-la como concluída.

#### Scenario: Mapa Geral em croqui com apenas um setor
- **WHEN** um croqui possui apenas 1 setor cadastrado e nenhum Mapa Geral configurado no pico
- **THEN** a tarefa de Mapa Geral da Etapa 1 SHALL conceder automaticamente `1000` pontos e constar como concluída.

#### Scenario: Extensão e proteções em croqui exclusivo de Boulders
- **WHEN** um croqui possui apenas escaladas da modalidade `Boulder` e nenhuma via encordada (`ViaEsportiva`, `ViaMovel` ou `ViaMultiplasEnfiadas`)
- **THEN** a tarefa de extensão e proteções de vias da Etapa 2 SHALL conceder automaticamente `100` pontos e constar como concluída.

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

### Requirement: Exibição em Cascata de Etapas Colapsáveis no Painel
A página "Painel" SHALL exibir as três etapas em seções colapsáveis (expandos) que se abrem em cascata automática conforme o progresso: a primeira etapa que ainda possuir tarefas pendentes SHALL iniciar expandida, enquanto as etapas anteriores já $100\%$ concluídas e as etapas posteriores SHALL iniciar recolhidas, permitindo expansão manual pelo usuário a qualquer momento.

#### Scenario: Transição automática da Etapa 1 para a Etapa 2
- **WHEN** o usuário conclui a última tarefa pendente da Etapa 1
- **THEN** a seção da Etapa 1 SHALL recolher-se automaticamente exibindo o selo de etapa concluída
- **AND** a seção da Etapa 2 SHALL expandir-se automaticamente exibindo suas tarefas.

#### Scenario: Transição automática da Etapa 2 para a Etapa 3
- **WHEN** a Etapa 1 e a Etapa 2 estão $100\%$ concluídas
- **THEN** as Etapas 1 e 2 SHALL apresentar-se recolhidas e a Etapa 3 SHALL apresentar-se expandida.

### Requirement: Ações Rápidas de Navegação Direta por Tarefa
Cada tarefa pendente exibida no Painel SHALL informar o ganho potencial de pontos (ex: `+500 pts`) e disponibilizar botões de ação rápida com verbos imperativos diretos (sem o prefixo `"Ir para: "`) que emitam a URI de contexto correspondente (`ContextoUIPath`), incluindo o sufixo `/campo:<nome_campo>` quando a pendência referir-se a um campo ou seção específica do formulário na aba "Dados", ou apontando para o mapa/aba correspondente nas abas "Mapas", "Navegação" e "Betas".
- **Desmembramento por Campo Pendente**: Quando uma tarefa avaliar múltiplos campos independentes de uma mesma entidade (como `nome`, `descricao` e `caminho_thumbnail` no croqui; `localizacao` e `url_google_maps` nos picos; extensão e proteções nas vias; associação e chave Pix nos picos; ou `revisado_manualmente` e `revisado_bounding_circle` no croqui), o avaliador SHALL gerar uma ação específica para cada campo efetivamente pendente com o respectivo sufixo `/campo:<nome_campo>`. Quando apenas `url_google_maps` estiver pendente no pico, a tarefa `etapa1_localizacao_picos` SHALL exibir apenas `"Adicionar link Google Maps"`.
- **Omissão do Nome do Pico em Croqui de Pico Único**: Nas tarefas avaliadas por pico (localização/Google Maps, instruções de acesso, Mapa Geral, malha de pontos de estrada, navegação do pico e associação/Pix), os rótulos das ações SHALL omitir o sufixo `(<Nome do Pico>)` quando o croqui possuir apenas 1 pico cadastrado (ex: `"Adicionar localização"`, `"Adicionar link Google Maps"`, `"Gerar mapa de pontos"`, `"Mapear navegação"`), e SHALL incluir `(<Nome do Pico>)` quando o croqui possuir 2 ou mais picos.
- **Navegação ao Campo de Destaque em Setores**: Na tarefa de escaladas de destaque nos setores (Etapa 2), quando um setor com escaladas não possuir nenhuma escalada marcada como destaque, a ação rápida SHALL apontar diretamente para o campo `destaque` da primeira escalada do setor (`.../expando:escaladas/item:0/campo:destaque`).

#### Scenario: Ações desmembradas de localização e Google Maps em croqui com um único pico
- **WHEN** um croqui possui apenas 1 pico (`"Gruta da Lapinha"`) sem coordenadas geográficas e sem `url_google_maps`
- **THEN** a tarefa de localização dos picos SHALL disponibilizar os botões `"Adicionar localização"` (com URI terminando em `/expando:picos/item:0/campo:localizacao`) e `"Adicionar link Google Maps"` (com URI terminando em `/expando:picos/item:0/campo:url_google_maps`), exibidos no card sem o prefixo `"Ir para: "`.

#### Scenario: Ações de pico em croqui com múltiplos picos
- **WHEN** um croqui possui 2 picos (`"Pico Norte"` e `"Pico Sul"`) e ambos estão sem `url_google_maps`
- **THEN** os botões de ação SHALL identificar cada pico no rótulo (`"Adicionar link Google Maps (Pico Norte)"` e `"Adicionar link Google Maps (Pico Sul)"`).

#### Scenario: Clique em ação rápida para gerar ou atualizar mapa de pontos de estrada
- **WHEN** um pico possui `localizacao` válida mas está sem malha atualizada e o usuário clica em `"Gerar mapa de pontos"` (ou `"Atualizar mapa de pontos"`)
- **THEN** o Painel SHALL emitir a URI `page:dados/node:root/node:Croqui/expando:picos/item:<idx>/campo:malha_estrada` para que a aba "Dados" role até o card `localizacao` do pico e foque diretamente no botão `"Gerar Mapa de Pontos"`.

#### Scenario: Clique em ação rápida para editar setor na aba Dados
- **WHEN** o usuário clica no botão `"Adicionar foto de capa (Setor Principal)"` de uma tarefa da Etapa 2
- **THEN** o editor SHALL alternar para a aba "Dados", selecionar o nó do setor na árvore e posicionar o formulário com scroll e foco diretamente no campo `caminho_imagem_capa`.

#### Scenario: Clique em ação rápida para mapear destinos ou trilhas na aba Navegação
- **WHEN** o usuário clica no botão de ação rápida de uma tarefa de estacionamento, destino de setor ou conflito de trilha da Etapa 2
- **THEN** o editor SHALL alternar para a aba `"Navegação"` (`page:navegacao/pico:<idx>`) selecionando o respectivo pico para edição imediata no mapa geográfico.

#### Scenario: Clique em ação rápida para escolher destaque em um setor
- **WHEN** um setor possui escaladas cadastradas mas nenhuma marcada com `destaque = true` e o usuário aciona o botão `"Escolher destaque em <Setor>"`
- **THEN** o editor SHALL navegar para a primeira escalada daquele setor na aba "Dados" e focar diretamente no campo `destaque`.

#### Scenario: Clique em ação rápida para abrir mapa na aba Mapas
- **WHEN** o usuário clica no botão de ação rápida de uma tarefa de mapeamento de escaladas ou desenho de linhas vetoriais de um setor que já possui mapa
- **THEN** o editor SHALL alternar para a aba "Mapas" e selecionar diretamente o mapa do respectivo setor.

### Requirement: Controle Client-Side de Publicação no Painel via Histórico
O cabeçalho do Painel SHALL exibir e controlar o estado de publicação do croqui (`publicar_croqui`) através de comandos na pilha global de histórico (`QUndoCommand`), habilitando a transição de `Rascunho` (`false`) para `Publicado` (`true`) exclusivamente quando $100\%$ das tarefas da Etapa 1 estiverem concluídas, sem bloquear o envio de Pull Requests de rascunho no botão "Propor Mudança".

#### Scenario: Croqui em rascunho com Etapa 1 incompleta
- **WHEN** o croqui está com `publicar_croqui = false` e possui pelo menos uma tarefa pendente na Etapa 1
- **THEN** a ação de marcar como `Publicado` no Painel SHALL permanecer desabilitada com mensagem orientando concluir a Etapa 1
- **AND** o botão global "Propor Mudança" na barra superior SHALL permanecer habilitado para envio de Pull Request como rascunho.

#### Scenario: Ativação de publicação após concluir a Etapa 1 com Undo/Redo
- **WHEN** todas as tarefas da Etapa 1 estão concluídas e o usuário aciona o botão para marcar o croqui como `Publicado` no Painel
- **THEN** o sistema SHALL empilhar um comando no histórico alterando `publicar_croqui` para `true`
- **AND** acionar Desfazer (Undo) SHALL reverter `publicar_croqui` para `false` atualizando o Painel.

#### Scenario: Croqui legado já publicado com pendências na Etapa 1
- **WHEN** um croqui carregado já possui `publicar_croqui = true`, mas apresenta tarefas incompletas na Etapa 1
- **THEN** o sistema SHALL preservar `publicar_croqui = true` sem despublicá-lo automaticamente, exibir aviso de pendências básicas no cabeçalho do Painel e manter a Etapa 1 expandida.

### Requirement: Pré-computação da Nota de Qualidade do Croqui no Índice
O pipeline de compilação e deploy do índice SHALL calcular a `nota_qualidade` de cada croqui publicado através do motor de avaliação e gravar o valor inteiro resultante no campo `resumo.precomputados.nota_qualidade` do `indice.binarypb`, refletindo-o também em `indice.yaml` e no relatório de saúde `STATUS_CROQUIS.md`.

#### Scenario: Compilação do índice com nota_qualidade pré-computada
- **WHEN** o pipeline de deploy gera os croquis e monta o `indice.binarypb`
- **THEN** cada `ResumoCroqui` no índice possui `precomputados.nota_qualidade` preenchido com a pontuação inteira calculada pelo avaliador de qualidade para aquele croqui.

#### Scenario: Reflexão de nota_qualidade no arquivo indice.yaml
- **WHEN** o arquivo `indice.yaml` é exportado para inspeção e depuração
- **THEN** a chave `nota_qualidade` está presente sob a seção `precomputados` de cada croqui com o respectivo valor numérico.

#### Scenario: Exibição da nota_qualidade no relatório STATUS_CROQUIS.md
- **WHEN** o relatório de saúde dos croquis (`STATUS_CROQUIS.md`) é gerado
- **THEN** a tabela Markdown inclui a coluna `Nota Qualidade` exibindo a pontuação calculada para cada croqui da base.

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
