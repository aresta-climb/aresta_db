# Spec Delta

## MODIFIED Requirements

### Requirement: Critérios da Etapa 2 e Etapa 3
O sistema SHALL avaliar na Etapa 2 (`100` pontos cada): estacionamentos e destinos posicionados ($\ge 90\%$) em `Pico.mapa_navegacao`, malha de trilhas conectada sem setores ilhados nem conflitos de waypoints abertos, extensão/proteções ($\ge 90\%$), traçados vetoriais, destaques, descrições ($\ge 50\%$), capas ($\ge 90\%$) e betas sem pendências em `curadoria_betas`. Na Etapa 3 (`10` pontos cada), SHALL avaliar créditos, abertura, parede, família/celular, associação/Pix e revisão.

#### Scenario: Avaliação completa das Etapas 2 e 3
- **WHEN** um croqui preenche gradualmente o grafo de navegação do pico (estacionamentos, destinos de setores conectados e trilhas sem conflitos), fichas técnicas de vias, vídeos de beta sem pendências de curadoria, créditos e conquistadores
- **THEN** cada critério das Etapas 2 e 3 SHALL somar até `100` e `10` pontos respectivamente à `nota_qualidade` total.

#### Scenario: Detecção de conflitos de waypoints ou setores desconectados na Etapa 2
- **WHEN** `Pico.mapa_navegacao` possui waypoints com conflito de texto aberto ou setores com destino desconectado de qualquer `EstacionamentoPico`
- **THEN** a tarefa de trilhas e conectividade de navegação da Etapa 2 (`100` pontos) SHALL constar como pendente e exibir ação rápida direcionada para `"page:navegacao"`.

#### Scenario: Detecção de betas pendentes em curadoria_betas na Etapa 2
- **WHEN** um croqui possui vídeos de beta aprovados nas escaladas, mas ainda possui candidatos em `betas_nao_scorados` ou `betas_nao_revisados` dentro de `curadoria_betas`
- **THEN** a tarefa `"Vídeos de beta e curadoria em dia"` na Etapa 2 (`100` pontos) SHALL constar como não concluída (`0` pontos) e exibir a ação rápida `"Revisar betas pendentes"` apontando para `"page:betas"`.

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
