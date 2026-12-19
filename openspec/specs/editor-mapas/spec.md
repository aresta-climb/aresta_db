# editor-mapas Specification

## Purpose
Fornecer um editor visual para gerenciar Pontos de Interesse (POI) em mapas de setores e grupos de um croqui, permitindo a marcação precisa de áreas e a sincronização com o banco de dados YAML.
## Requirements
### Requirement: Editor de Pontos de Interesse (POI) em Mapas
O sistema SHALL fornecer um editor visual para gerenciar Pontos de Interesse (POI) e Referências em mapas de setores e grupos de um croqui, acessível primariamente integrado no painel principal em sua própria aba, respondendo a comandos da QUndoStack global e lendo diretamente do `CroquiModel`. A interface SHALL ser estruturada em três painéis horizontais (Mapas à esquerda, Visualizador ao centro, Referências à direita). O Visualizador ao centro SHALL suportar navegação através do arrasto da visualização (panning) quando o usuário clicar e arrastar no fundo da imagem (fora dos POIs). O editor visual SHALL suportar a renderização, criação e manipulação das geometrias `circulo`, `quadrado`, `retangulo` e `poligono`.
- **Filtragem Reativa da Lista de Mapas**: O sistema SHALL reconstruir a lista de mapas na barra lateral apenas em resposta a alterações estruturais ou mutações que afetem mensagens de mapas, ignorando eventos de alteração de campos puramente textuais (como descrições e conteúdos markdown).

#### Scenario: Acesso Embutido na Árvore de Dados
- **WHEN** o usuário seleciona um nó correspondente a um mapa na árvore do Editor de Dados e clica para abri-lo
- **THEN** o sistema SHALL carregar a aba de mapas na JanelaPrincipal, focando na visualização e edição do mapa e de seus Pontos de Interesse, com o estado sincronizado pelo `CroquiModel`.

#### Scenario: Visualização de mapas disponíveis
- **WHEN** o usuário abre a aba do editor de mapas
- **THEN** o sistema SHALL listar, na barra lateral, todos os mapas (`Mapa` protobuf messages) disponíveis na hierarquia do `CroquiModel` carregado.

#### Scenario: Arrasto da visualização pelo fundo do mapa
- **WHEN** o usuário clica em uma área do mapa (Visualizador) que não contém um POI e arrasta o cursor
- **THEN** o sistema SHALL mover a visualização do mapa (panning) correspondente ao movimento do mouse

#### Scenario: Manipulação de Quadrados e Polígonos
- **WHEN** o usuário visualiza ou interage com um mapa que possua os novos formatos de POI
- **THEN** o sistema SHALL renderizar adequadamente `quadrado` e `poligono` no visualizador

#### Scenario: Rejeição de Atualização da Lista por Alteração Textual
- **WHEN** um campo textual (`conteudo`, `descricao`, etc.) for alterado no modelo
- **THEN** o Editor de Mapas não deve reconstruir a lista lateral de mapas.


### Requirement: Substituição de Imagem no Editor de Mapas em Memória RAM
O sistema SHALL permitir a substituição da imagem de fundo de um mapa existente (tanto pelo Editor de Mapas quanto pelo Editor de Dados) através do wizard unificado de duas abas (`"Importar Nova Imagem"` com recorte e `"Imagens do Croqui"`), atualizando a imagem em memória RAM, sincronizando `largura_mapa` e `altura_mapa` e oferecendo reajuste proporcional opcional dos Pontos de Interesse (POIs) em um único `CmdMacro` reversível no histórico.

#### Scenario: Substituição de Imagem Bem-Sucedida com Undo/Redo
- **WHEN** o usuário aciona `"Substituir Imagem..."` em um mapa e confirma uma imagem com as mesmas dimensões ($W_{\text{novo}} = W_{\text{antigo}}$ e $H_{\text{novo}} = H_{\text{antigo}}$)
- **THEN** o sistema SHALL atualizar o buffer em memória RAM e o campo `caminho_imagem_mapa` via `CmdMacro` e recarregar a imagem de fundo na cena preservando as coordenadas originais dos POIs, permitindo desfazer e refazer a operação

#### Scenario: Substituição de Imagem com Mudança de Resolução e Reajuste Proporcional de POIs
- **WHEN** o usuário substitui a imagem de um mapa que possui POIs por uma imagem com nova resolução ($W_{\text{novo}} \times H_{\text{novo}} \neq W_{\text{antigo}} \times H_{\text{antigo}}$) mantendo marcada a opção de reajuste proporcional de POIs
- **THEN** o sistema SHALL atualizar a imagem em memória RAM, atualizar `largura_mapa` e `altura_mapa` e reescalar proporcionalmente todos os POIs do mapa em um único `CmdMacro` atômico

#### Scenario: Desfazer Substituição com Reajuste Proporcional de POIs
- **WHEN** o usuário aciona Desfazer (`Undo`) após substituir a imagem de um mapa com mudança de resolução e reajuste de POIs
- **THEN** o sistema SHALL restaurar em uma única operação os bytes e caminho da imagem anterior, as dimensões `largura_mapa` e `altura_mapa` originais e as coordenadas e dimensões exatas de todos os POIs

### Requirement: Sincronização Reativa Global do Mapa
O sistema SHALL sincronizar automaticamente a cena e a imagem de fundo do mapa ativo sempre que os bytes da imagem, `caminho_imagem_mapa`, dimensões (`largura_mapa`/`altura_mapa`) ou o estado persistido (`croqui_salvo`) mudarem via UI ou MCP, sem exigir troca manual de seleção na lista.

#### Scenario: Atualização Automática ao Alterar Imagem no Editor de Imagens
- **WHEN** a imagem do mapa atual for substituída ou modificada no Editor de Imagens mantendo o mesmo caminho de arquivo
- **THEN** o Editor de Mapas SHALL detectar o sinal `imagem_alterada` e recarregar a nova imagem de fundo da memória RAM sem desalinhar os POIs existentes.

#### Scenario: Atualização Automática ao Trocar caminho_imagem_mapa para Novo Arquivo via MCP ou Dados
- **WHEN** um mapa está aberto no `WidgetEditorMapas` e o campo `caminho_imagem_mapa` (e opcionalmente os bytes da nova imagem) é alterado para um novo nome de arquivo via MCP (`aresta_alterar_campo_imagem` ou `aresta_alterar_campo`) ou via `CmdMacro`
- **THEN** o `WidgetEditorMapas` SHALL atualizar o rótulo na lista lateral e re-renderizar imediatamente a cena ativa com a nova imagem de fundo sem exigir troca manual de seleção.

#### Scenario: Sincronização Após Salvamento via MCP
- **WHEN** o salvamento do croqui é concluído via `aresta_salvar` no MCP (emitindo `croqui_salvo` no `CroquiModel`)
- **THEN** o `WidgetEditorMapas` SHALL ressincronizar o mapa ativo caso sua imagem ou estado persistido tenham sido atualizados.

### Requirement: Acesso Direto do Mapa ao Editor de Imagens
O sistema SHALL fornecer uma ação na barra de ferramentas do Editor de Mapas para abrir e focar a imagem do mapa atualmente selecionado dentro do Editor de Imagens.

#### Scenario: Foco da Imagem no Editor de Imagens
- **WHEN** o usuário clica no botão "Abrir no Editor de Imagens" no Editor de Mapas
- **THEN** o sistema SHALL comutar a visualização para a aba de Imagens da Janela Principal e selecionar o arquivo de imagem do mapa atual.

### Requirement: Diálogo Robusto de Adição de Mapas
O sistema SHALL fornecer um diálogo unificado para adição e substituição de mapas contendo duas abas (`"Importar Nova Imagem"` com seleção de arquivo, Drag & Drop, barra de recorte interativo *rubber-band crop*, painel de metadados ricos e pré-processamento WebP em RAM; e `"Imagens do Croqui"` com busca textual e grade de miniaturas do disco e da memória RAM carregada sob demanda), validação de nomes e opção de reajuste proporcional de POIs no modo de substituição, abrindo instantaneamente sem decodificar a galeria durante a inicialização.

#### Scenario: Abertura Instantânea na Aba de Importação sem Bloqueio da Galeria
- **WHEN** o diálogo unificado de mapas e imagens é instanciado na aba inicial `"Importar Nova Imagem"`
- **THEN** o sistema SHALL abrir a janela imediatamente sem ler nem decodificar os arquivos da pasta `imagens/` no construtor, postergando o carregamento da galeria até que o usuário alterne para a aba `"Imagens do Croqui"`

#### Scenario: Seleção de Arquivo com Exibição de Metadados e Pré-processamento
- **WHEN** o usuário seleciona ou arrasta um arquivo de imagem na aba `"Importar Nova Imagem"` do diálogo de mapa
- **THEN** o sistema SHALL exibir a pré-visualização gráfica com suporte a seleção de área de recorte (`✂ Recortar Área Selecionada` e `↺ Reverter Imagem Original`), apresentar resolução ($W \times H$), tamanho e formato nos metadados e pré-processar os bytes para WebP

#### Scenario: Seleção de Imagem na Galeria do Croqui
- **WHEN** o usuário alterna para a aba `"Imagens do Croqui"`, filtra ou seleciona uma miniatura existente na pasta `imagens/` ou em `_imagens_em_memoria`
- **THEN** o sistema SHALL exibir miniaturas `96x96` reutilizando cache em memória (invalidado automaticamente por alteração em disco ou RAM), carregar os bytes completos e metadados apenas do item selecionado e habilitar a confirmação sem exigir reimportação de arquivo externo

#### Scenario: Validação de Conflito de Nomes em Tempo Real
- **WHEN** o diálogo opera em modo de adição e o usuário digita um nome de arquivo que já existe no buffer de memória RAM (`_imagens_em_memoria`) ou na pasta `imagens/` do disco
- **THEN** o sistema SHALL exibir alerta indicando o conflito e desabilitar a confirmação
- **WHEN** o diálogo opera em modo de substituição com destino fixo (`caminho_destino_fixo`)
- **THEN** o sistema SHALL permitir a substituição sobre o caminho alvo sem bloquear por colisão consigo mesmo

### Requirement: Ferramenta de Desenho e Edição de Traçados Vetoriais de Vias
O sistema SHALL fornecer uma ferramenta visual ("Nova Linha" / Caneta) no painel lateral do Editor de Mapas para permitir o desenho interativo de trajetos de vias e boulders diretamente sobre a imagem do mapa, calculando e exibindo a Spline Catmull-Rom em tempo real conforme os pontos são clicados.

#### Scenario: Início e Conclusão de Desenho de Linha
- **WHEN** o usuário clica no botão "Nova Linha", clica em múltiplos pontos da rocha na cena e confirma o término com duplo clique ou tecla Enter
- **THEN** o sistema SHALL criar um novo elemento visual do tipo `linha` com nós tipados (`CIRCULO_IDENTIFICADOR`, `PASSAGEM`, `TOP_PARADA`), calcular a curva suave na cena e registrar a adição no `CroquiModel` via `QUndoCommand`.

#### Scenario: Cancelamento do Desenho de Linha
- **WHEN** o usuário está no modo de desenho de linha e pressiona a tecla Esc ou botão direito sem nós suficientes
- **THEN** o sistema SHALL cancelar a operação, remover a linha temporária da cena e restaurar o cursor padrão de navegação.

### Requirement: Seletor de Cores de Alto Contraste para Elementos do Mapa
O sistema SHALL fornecer seletor visual de cores (paleta de alto contraste, cor personalizada e restauração para o padrão, via `QUndoCommand`) para linhas, nós visíveis de linha e formas geométricas do mapa. Para nós de linha, a cor efetiva SHALL ser `no.cor` se definida ou `linha.cor` se ausente (sem fallback `#FFD600`), preservando o padrão vermelho para `CRUX` e fundo `#1A1A1A` para círculos identificadores quando `no.cor` estiver ausente, bem como a cor e `preenchido` após `hoverLeaveEvent` e `remover_destaque_pois`.

#### Scenario: Alteração de Cor de Traçado
- **WHEN** o usuário seleciona uma nova cor na paleta para uma linha existente
- **THEN** o sistema SHALL atualizar a cor da linha e de seus marcadores sem cor própria (incluindo `TOP_PARADA` e `PARADA_INTERMEDIARIA`) na cena imediatamente e registrar o comando de alteração de cor na pilha de histórico.

#### Scenario: Alteração de Cor Individual de Nó via Menu de Contexto
- **WHEN** o usuário clica com o botão direito sobre um nó visível de linha (ex.: `TOP_PARADA`, `PARADA_INTERMEDIARIA`, `PROTECAO_FIXA`, `CRUX`, `CIRCULO_IDENTIFICADOR`, `SETA_DIRECIONAL`) e seleciona uma cor no submenu `"Mudar Cor"`
- **THEN** o sistema SHALL gravar `cor` exclusivamente naquele `NoTrajeto` via `QUndoCommand` e renderizar o símbolo com a cor escolhida sem alterar a cor da linha pai nem dos demais nós.

#### Scenario: Restauração de Cor do Nó para a Cor da Linha
- **WHEN** o usuário seleciona `"Cor da Linha (Padrão)"` no submenu `"Mudar Cor"` de um nó que possuía `cor` customizada
- **THEN** o sistema SHALL limpar o campo `cor` daquele `NoTrajeto` via `QUndoCommand` e voltar a renderizar o símbolo herdando `linha.cor` (ou vermelho `#FF1744` para `CRUX` e fundo `#1A1A1A` para círculos identificadores).

#### Scenario: Alteração de Cor de Formas Geométricas via Menu de Contexto
- **WHEN** o usuário clica com botão direito sobre um círculo, retângulo, quadrado ou polígono e seleciona uma cor da paleta ou uma cor personalizada
- **THEN** o sistema SHALL atualizar visualmente a borda e o preenchimento da forma geométrica na cena imediatamente, além das alças de vértices no caso de polígonos, e registrar a alteração no histórico de comandos (`QUndoStack`).

#### Scenario: Restauração da Cor Padrão do Sistema
- **WHEN** o usuário seleciona a opção "Padrão do Sistema" no submenu de cores de uma forma geométrica
- **THEN** o sistema SHALL remover a cor customizada do elemento, restaurar as cores originais da geometria (verde para círculos/retângulos e azul para polígonos, respeitando `preenchido`) e registrar a alteração no histórico de comandos.

#### Scenario: Preservação de Cor Customizada após Hover e Destaque de Referência
- **WHEN** um Ponto de Interesse possui cor customizada (ex: `#000000` ou `#808080`) e o cursor do mouse sai do elemento ou de um card de referência na barra lateral
- **THEN** o sistema SHALL restaurar a cor customizada e o estilo de preenchimento configurados no POI em vez de sobrescrevê-lo com verde padrão.

#### Scenario: Desfazer e Refazer Alteração de Cor
- **WHEN** o usuário executa desfazer (Undo) ou refazer (Redo) após alterar a cor de uma forma geométrica ou de um nó de linha
- **THEN** o sistema SHALL atualizar a renderização do elemento na cena imediatamente para refletir a cor correspondente ao estado restaurado.

### Requirement: Manipulação e Alteração de Tipos de Nós com Undo/Redo
O sistema SHALL permitir selecionar, mover, alterar o tipo e remover nós de linhas no Editor de Mapas via `QUndoStack`. Converter para `PASSAGEM` SHALL limpar `raio`, `rotulo`, `tamanho_fonte` e `cor` e renderizar sempre com raio fixo `4px`; trocar entre famílias incompatíveis SHALL resetar `raio` sem preencher `rotulo` com `uid`. Em linhas com `<= 2` nós, a ação de remoção e `Delete`/`Backspace` no nó SHALL oferecer e executar a deleção da linha inteira.

#### Scenario: Movimentação de Nó de Traçado com Recálculo em Tempo Real
- **WHEN** o usuário clica e arrasta uma alça de nó de uma linha existente na cena
- **THEN** o sistema SHALL recalcular a spline suave continuamente durante o arrasto e, ao soltar o botão do mouse, registrar o comando de movimentação de nó na pilha de histórico.

#### Scenario: Alteração de Tipo de Nó via Menu de Contexto
- **WHEN** o usuário clica com botão direito sobre um nó da linha e seleciona um tipo semântico (ex: "Proteção Fixa", "Crux", "Parada / Top")
- **THEN** o sistema SHALL atualizar a renderização do nó para o ícone correspondente com a escala adequada ao novo tipo e registrar a modificação no modelo via comando de histórico.

#### Scenario: Conversão de Círculo Identificador para Invisível (PASSAGEM)
- **WHEN** o usuário altera um nó do tipo `CIRCULO_IDENTIFICADOR` (inclusive com `raio` customizado, `rotulo`, `tamanho_fonte` e `cor`) para `PASSAGEM` (`Invisível (Curva)`)
- **THEN** o sistema SHALL remover `raio`, `rotulo`, `tamanho_fonte` e `cor` do nó no modelo Protobuf via `QUndoCommand` e renderizá-lo imediatamente como um ponto discreto de `4px` no editor, sem permanecer como círculo grande e sem reservar seu rótulo antigo na numeração do setor.

#### Scenario: Remoção de Nó em Linha com Mais de 2 Nós
- **WHEN** uma linha possui 3 ou mais nós e o usuário aciona `"Remover este Nó"` no menu de contexto ou pressiona `Delete`/`Backspace` com o nó selecionado
- **THEN** o sistema SHALL remover o nó selecionado, recalcular a spline e registrar a alteração no histórico.

#### Scenario: Deleção da Linha Inteira ao Remover Nó em Linha com 2 Nós
- **WHEN** uma linha possui apenas 2 nós e o usuário abre o menu de contexto de um nó ou pressiona `Delete`/`Backspace` com o nó selecionado
- **THEN** o menu de contexto SHALL exibir `"Deletar Linha Inteira"` em vez de `"Remover este Nó"` e acionar essa ação (ou a tecla `Delete`/`Backspace`) SHALL deletar o POI da linha inteira via `QUndoCommand` reversível.

#### Scenario: Inserção de Nó Intermediário
- **WHEN** o usuário clica com o botão direito sobre um segmento da linha e seleciona "Inserir Nó"
- **THEN** o sistema SHALL inserir um novo nó de `PASSAGEM` nas coordenadas clicadas, recalcular a spline e registrar a alteração no histórico.

### Requirement: Sincronização Estrutural Reativa e Validação de Mapa Ativo
O `WidgetEditorMapas` SHALL reagir imediatamente a alterações estruturais na lista de mapas do modelo (`CroquiModel`), incluindo adições e remoções de itens no campo `mapas`. Ao detectar remoção ou substituição de mapas, a interface SHALL reconstruir a lista lateral de mapas. Se o mapa atualmente exibido (`msg_mapa_proxy`) tiver sido removido ou não pertencer mais à árvore ativa do croqui, o `WidgetEditorMapas` SHALL descarregar a cena gráfica e o painel de referências, resetando a seleção. Além disso, antes de iniciar o desenho ou registrar novos elementos (POIs, linhas, nós, referências), o `WidgetEditorMapas` SHALL validar se o mapa atual ainda pertence à árvore ativa, bloqueando mutações órfãs.

#### Scenario: Remoção de mapa atualmente visualizado no editor
- **WHEN** um mapa selecionado no `WidgetEditorMapas` for removido da árvore do croqui por um comando do histórico
- **THEN** o `WidgetEditorMapas` SHALL detectar a remoção, atualizar a lista lateral de mapas, descarregar a cena gráfica e invalidar a referência ao mapa removido

#### Scenario: Tentativa de desenhar ou adicionar elementos em mapa não sincronizado
- **WHEN** o usuário tentar adicionar um POI, traçado ou referência sobre uma referência de mapa que não pertença à árvore ativa
- **THEN** o editor SHALL rejeitar a ação, emitir aviso visual e sincronizar a seleção com os mapas válidos existentes

#### Scenario: Restauração/Desfazer (Undo) da remoção de um mapa
- **WHEN** o usuário desfaz a remoção de um mapa no histórico
- **THEN** o `WidgetEditorMapas` SHALL atualizar a lista lateral incluindo o mapa restaurado e permitir sua seleção e edição normal

### Requirement: Unicidade Estrita de Identificadores de POI e Rótulo Inicial de Rotas
O sistema SHALL garantir identificadores de POI estritamente únicos para cada novo traçado ou elemento inserido no mapa ativo e no setor, impedindo colisões de chaves e referências duplicadas. Ao criar uma nova rota, o sistema SHALL calcular o próximo número de início sequencial disponível e gerar um ID de linha único considerando prioritariamente os POIs do mapa ativo e os mapas do setor desembrulhado, garantindo reversão completa e remoção de todos os itens gráficos da cena no histórico (Undo/Redo).

#### Scenario: Adição sequencial de múltiplas rotas avulsas ou conectadas no mapa ativo
- **WHEN** o usuário adiciona sucessivas rotas em um mapa
- **THEN** cada rota criada SHALL receber um ID de POI único (ex: `linha_1`, `linha_2`, `linha_3`), nós de início com números sequenciais distintos e não colidentes, e referências que apontem exclusivamente para os IDs de seus respectivos segmentos.

#### Scenario: Resolução de setor envelopado em ArquivoSetor ou proxy
- **WHEN** o setor fornecido estiver envelopado em mensagem `ArquivoSetor` (com conteúdo aninhado em `conteudo.mapas`) ou através de proxies de leitura
- **THEN** o sistema SHALL desembrulhar o setor corretamente para localizar todos os IDs e rótulos já existentes em todos os mapas do setor.

#### Scenario: Seleção independente de rotas no editor
- **WHEN** o usuário clica sobre o traçado de uma rota ou seleciona seu card de referência na barra lateral
- **THEN** apenas os segmentos pertencentes àquela rota específica SHALL ser destacados visualmente, sem selecionar ou destacar rotas vizinhas.

### Requirement: Preservação de POIs Não-Linha e Reversibilidade Atômica no Undo/Redo
O sistema SHALL garantir que operações de criação ou edição de rotas preservem intactos todos os demais pontos de interesse existentes (incluindo círculos, retângulos e os nós finais de todas as demais linhas não fatiadas do mapa), sem alterar automaticamente tipos ou rótulos finais de outras rotas, e permitindo que o histórico (`QUndoStack`) reverta a adição de forma limpa.

#### Scenario: Adição de nova rota preservando finais de outras rotas no mapa
- **WHEN** o usuário adiciona uma nova rota em um mapa que já possui outras linhas com símbolos finais configurados (ex.: `TOP_PARADA [XX]`, `CIRCULO_IDENTIFICADOR`, `SETA_DIRECIONAL`)
- **THEN** o sistema SHALL manter inalterados o tipo, o rótulo, o raio e a cor dos nós finais de todas as demais linhas do mapa.

#### Scenario: Adição de nova rota em mapa contendo círculos ou outros POIs pré-existentes
- **WHEN** o usuário adiciona uma nova rota em um mapa que já contém círculos ou retângulos intercalados antes da nova linha
- **THEN** o sistema SHALL preservar intactos todos os círculos e retângulos existentes sem sobrescrever nenhum item por descompasso de índices.

#### Scenario: Desfazer atômico de rota sem deixar traçados órfãos na tela
- **WHEN** o usuário aciona Desfazer (Undo) após adicionar uma nova rota
- **THEN** todos os elementos visuais daquela rota SHALL ser imediatamente removidos da cena gráfica (`QGraphicsScene`), sem deixar traçados órfãos visíveis e restaurando o estado original de todos os demais POIs do mapa.

### Requirement: Cancelamento Seguro de Modos Interativos e Integridade do Ciclo de Vida da Cena
O `WidgetEditorMapas` SHALL cancelar e limpar proativamente todos os modos interativos temporários de desenho, medição e anotação (incluindo modo de polígono, traçado de novas rotas, modo de conversão de caixas, modo de linkagem e modo de câmera) e sobreposições visuais transitórias (como sobreposições de enquadramento de câmera em hover e em edição ativa) sempre que a cena gráfica for descarregada, recarregada ou quando o mapa ativo for alternado. O sistema SHALL garantir a integridade dos itens temporários descartados em memória, impedindo tentativas de acesso ou mutação a objetos gráficos C++ previamente destruídos pelo Qt e prevenindo exceções de ciclo de vida (`libshiboken`).

#### Scenario: Troca de mapa durante desenho de polígono
- **WHEN** o usuário ativar o modo de desenho de polígono em um mapa e subsequentemente selecionar outro mapa na lista lateral
- **THEN** o `WidgetEditorMapas` SHALL cancelar imediatamente o modo de desenho ativo, desativando cursores e descartando itens temporários de cena com segurança
- **AND** novos cliques na área do novo mapa não SHALL tentar acessar itens da cena anterior nem lançar exceções de runtime do Shiboken

#### Scenario: Recarregamento de mapa com clear de cena
- **WHEN** a cena gráfica for recarregada ou limpa através de `carregar_mapa`, `descarregar_mapa` ou `_renderizar_mapa` enquanto um modo interativo (desenho de polígono ou nova rota) estiver em andamento
- **THEN** o sistema SHALL cancelar com segurança o modo interativo antes ou durante a limpeza da cena
- **AND** a rotina de remoção de itens temporários SHALL verificar se os objetos gráficos subjacentes ainda são válidos antes de solicitar sua remoção à cena

#### Scenario: Tentativa de clique com item temporário descartado
- **WHEN** ocorrer um evento de mouse (`mousePressEvent`, `mouseMoveEvent`) em um estado de desenho cujo item gráfico temporário tenha sido invalidado em C++
- **THEN** o sistema SHALL identificar a perda de validade do item gráfico (`shiboken6.isValid() == False` ou divergência de cena) e abortar a operação ou reiniciar o item sem propagar erro fatal de execução

#### Scenario: Passagem de cursor sobre referência após limpeza ou recarregamento de cena
- **WHEN** uma sobreposição de enquadramento de câmera (`item_hover_camera_overlay`) tiver sido adicionada à cena e a cena for subsequentemente limpa via `cena.clear()`, troca de mapa ou descarregamento
- **THEN** o sistema SHALL invalidar e anular o ponteiro de sobreposição em Python
- **AND** na passagem subsequente do cursor do mouse sobre qualquer referência (com ou sem ajuste de câmera), o sistema SHALL verificar a validade do objeto em C++ e a pertinência à cena atual antes de qualquer chamada a métodos do item (como `setVisible`), recriando o item com segurança na cena ativa se necessário e impedindo exceções do Shiboken

#### Scenario: Entrada em modo de câmera após limpeza de cena
- **WHEN** a cena gráfica for limpa ou recriada após a utilização anterior do modo de câmera
- **THEN** o `WidgetEditorMapas` SHALL verificar a integridade física de `item_camera_overlay` via `shiboken6.isValid()` e correspondência de cena ativa antes de invocar qualquer mutação ou visibilidade, instanciando um novo item limpo na cena atual caso o anterior tenha sido destruído

### Requirement: Reajuste Proporcional Puro de Geometrias de POIs
O sistema SHALL fornecer na biblioteca pura `editor/core/geometrias_poi.py` a função `redimensionar_pois_proporcionalmente` capaz de reescalar as coordenadas, dimensões, espessuras de linha (`linha.espessura`), raios de nós (`no.raio`) e tamanhos de fonte (`tamanho_fonte`) de todas as geometrias de `PontoDeInteresse` (`circulo`, `quadrado`, `retangulo`, `poligono` e `linha.conteudo.nos`) de $(W_{\text{antigo}}, H_{\text{antigo}})$ para $(W_{\text{novo}}, H_{\text{novo}})$.

#### Scenario: Reajuste proporcional de círculos, quadrados, retângulos, polígonos e linhas
- **WHEN** `redimensionar_pois_proporcionalmente` é invocada com uma lista de POIs e fatores de escala $s_x = W_{\text{novo}} / W_{\text{antigo}}$ e $s_y = H_{\text{novo}} / H_{\text{antigo}}$
- **THEN** a função SHALL retornar novas mensagens `PontoDeInteresse` com coordenadas `x` e `comprimento` multiplicados por $s_x$, coordenadas `y` e `largura` multiplicadas por $s_y$, `raio`, `lado`, `linha.espessura` (quando $> 0$), `no.raio` (quando $> 0$) e `tamanho_fonte` (quando $> 0$, tanto no POI quanto nos nós de linha) multiplicados pela média geométrica $\sqrt{s_x \cdot s_y}$ (com mínimo $1$), e todos os vértices de `poligono` e nós de `linha.conteudo.nos` reescalados por $(s_x, s_y)$

### Requirement: Dimensionamento Automático e Manual do Texto Visível em Pontos de Interesse
O sistema SHALL suportar o campo opcional `tamanho_fonte` em `Mapa.PontoDeInteresse` para controlar o tamanho da fonte de `texto_visivel`. Quando `tamanho_fonte` estiver ausente ou for `0`, o editor SHALL calcular o tamanho da fonte proporcionalmente às dimensões da geometria (`circulo`, `retangulo`, `quadrado`) e atualizá-lo ao redimensionar o POI. O usuário SHALL poder definir ou redefinir `tamanho_fonte` pelo menu de contexto e pelo diálogo de edição com Undo/Redo.

#### Scenario: Escala automática do texto visível ao criar e redimensionar retângulo, círculo ou quadrado
- **WHEN** um Ponto de Interesse do tipo `retangulo`, `circulo` ou `quadrado` possui `texto_visivel` preenchido (ex: `"132"`), `tamanho_fonte` igual a `0` (automático) e o usuário redimensiona a forma segurando `Ctrl + arrastar`
- **THEN** o sistema SHALL recalcular o tamanho da fonte proporcionalmente às novas dimensões da forma, centralizar o texto dentro da área e registrar a alteração no histórico ao soltar o mouse.

#### Scenario: Definição manual de tamanho_fonte pelo menu de contexto ou diálogo de edição
- **WHEN** o usuário define um valor explícito de `tamanho_fonte` (ex: `18`) para um Ponto de Interesse através da ação `"Tamanho da Fonte..."` no menu de contexto ou pelo diálogo de edição do POI
- **THEN** o sistema SHALL aplicar exatamente o tamanho de fonte configurado ao `texto_visivel`, persistir o campo `tamanho_fonte` no modelo Protobuf via comando no histórico (`QUndoStack`) e manter esse tamanho fixo mesmo se a caixa geométrica for redimensionada.

#### Scenario: Restauração para tamanho de fonte automático
- **WHEN** o usuário define `tamanho_fonte` como `0` (Automático) no diálogo de edição ou menu de contexto de um Ponto de Interesse
- **THEN** o sistema SHALL remover a sobrescrita manual de `tamanho_fonte` no modelo Protobuf via comando no histórico e voltar a dimensionar a fonte automaticamente conforme a geometria do POI.

### Requirement: Preenchimento Sólido Opaco e Contraste Automático em Pontos de Interesse
O sistema SHALL suportar o campo booleano opcional `preenchido` em `Mapa.PontoDeInteresse` para renderizar formas geométricas (`circulo`, `retangulo`, `quadrado` e `poligono`) com fundo 100% opaco na cor ativa do elemento e ajustar automaticamente a cor de `texto_visivel` para alto contraste (branco em fundo escuro, preto em fundo claro). O usuário SHALL poder alternar `preenchido` pelo diálogo de edição e pelo menu de contexto com suporte a Undo/Redo, mantendo o destaque Ciano ao selecionar a referência.

#### Scenario: Criação e alternância de círculo opaco sem texto vinculado a referência
- **WHEN** o usuário cria um círculo sem texto com `preenchido = true` e cor `#000000` (ou alterna `"Alternar Preenchimento (Opaco / Translúcido)"` no menu de contexto) e o vincula a uma `Referencia`
- **THEN** o círculo SHALL ser renderizado com preenchimento preto 100% opaco no estado normal e SHALL receber destaque Ciano vibrante quando a referência vinculada for selecionada ou receber hover, permitindo desfazer e refazer a alteração de preenchimento.

#### Scenario: Contraste automático de texto visível em forma preenchida
- **WHEN** um Ponto de Interesse possui `preenchido = true` e `texto_visivel` preenchido
- **THEN** o sistema SHALL renderizar o texto em branco (`#FFFFFF`) quando a luminância da cor de fundo for escura e em preto (`#000000`) quando a cor de fundo for clara.

### Requirement: Criação de POIs Sem Rótulo e Explicação Contextual no Diálogo de Edição
O diálogo de edição de Ponto de Interesse SHALL permitir confirmar a criação ou edição de um elemento mesmo quando `rotulo` e `texto_visivel` estiverem vazios, gerando `uid` automaticamente quando omitido. O diálogo SHALL exibir ícones informativos (`ⓘ`) com tooltips explicando a diferença entre o ID interno (`uid`), o Rótulo lógico da referência (`rotulo`, exibido na lista do aplicativo) e o Texto Visível (`texto_visivel`, desenhado sobre a imagem do mapa).

#### Scenario: Confirmação de POI mudo (sem rótulo e sem texto visível)
- **WHEN** o usuário abre o diálogo de edição para criar um novo POI, deixa `rotulo` e `texto_visivel` vazios e clica em OK
- **THEN** o botão OK SHALL estar habilitado e o sistema SHALL criar o POI com um `uid` UUIDv4 válido e `rotulo` vazio, sem poluir o codenome extraído da referência à qual venha a ser vinculado.

#### Scenario: Exibição de tooltips explicativos nos ícones de informação do diálogo
- **WHEN** o usuário inspeciona os ícones `ⓘ` ao lado dos campos `ID (UID)`, `Rótulo (Codenome)` e `Texto Visível` no diálogo de edição de POI
- **THEN** cada ícone SHALL apresentar um tooltip claro explicando sua finalidade e a diferença entre o identificador lógico da referência (`rotulo`) e o texto desenhado sobre a arte do mapa (`texto_visivel`).

### Requirement: Redimensionamento Interativo e em Lote de Nós e Espessura de Linhas
O sistema SHALL permitir redimensionar nós visíveis de linha (`tipo != PASSAGEM`) via `Ctrl + arrastar` no mapa, escalando o símbolo por `raio` (e fonte automática) via histórico. O painel lateral SHALL fornecer sliders em lote (`-50%` a `+50%`) para `Nós de Linha` (ignorando nós `PASSAGEM`) e `Espessura de Linhas`, atualizando também posição e fonte nos sliders de `Retângulos` e `Quadrados`.

#### Scenario: Redimensionamento de nó de linha com Ctrl + arrastar
- **WHEN** o usuário segura `Ctrl`, clica e arrasta sobre qualquer nó visível de uma linha (`CIRCULO_IDENTIFICADOR`, `PROTECAO_FIXA`, `PARADA_INTERMEDIARIA`, `TOP_PARADA`, `CRUX`, `PROTECAO_MOVEL`, `SETA_DIRECIONAL`, etc.)
- **THEN** o sistema SHALL redimensionar o raio visual do nó (e o tamanho da fonte quando automático) em tempo real durante o arraste e registrar um único comando reversível no `QUndoStack` ao soltar o mouse.

#### Scenario: Redimensionamento em lote de Nós de Linha e Espessura de Linhas via sliders
- **WHEN** o usuário move e solta o slider bulk de `Nós de Linha` ou `Espessura Linhas` no painel lateral
- **THEN** o sistema SHALL escalar em tempo real os raios apenas dos nós visíveis (`tipo != PASSAGEM`) — mantendo nós `PASSAGEM` intactos sem gravar `raio` — ou a espessura de todas as linhas do mapa ativo, registrar as alterações agrupadas em `CmdMacro` no histórico e retornar o slider para `0%`.

#### Scenario: Atualização de texto e reset do slider bulk de Quadrados e Retângulos
- **WHEN** o usuário move e solta os sliders bulk de `Retângulos` ou `Quadrados`
- **THEN** o sistema SHALL atualizar em tempo real a posição e o tamanho da fonte automática dos textos visíveis durante o arraste e resetar ambos os sliders e rótulos percentuais para `0%` ao soltar.

### Requirement: Criação Posicionada no Clique, Auto-Vinculação, Memória de Estilo e Duplicação
O Editor de Mapas SHALL fornecer menu de contexto no fundo do mapa para adicionar Círculo, Ponto Opaco, Retângulo ou Nova Rota diretamente na coordenada clicada, auto-vinculando o novo POI à referência selecionada (ou ativa em vinculação) no painel lateral. O editor SHALL memorizar na sessão o último estilo e dimensões usados ao criar novos POIs e fornecer a ação "Duplicar Elemento" no menu de contexto de POIs existentes com Undo/Redo.

#### Scenario: Adição de Ponto Opaco ou Círculo no ponto clicado com auto-vinculação à referência selecionada
- **WHEN** uma referência está selecionada no `PainelReferencias` e o usuário clica com o botão direito em um ponto vazio do mapa e aciona `"Adicionar Ponto Opaco Aqui"` (ou `"Adicionar Círculo Aqui..."`)
- **THEN** o sistema SHALL criar o novo POI centrado exatamente na coordenada da cena onde ocorreu o clique e adicioná-lo automaticamente a `pontos_uids` da referência selecionada em uma operação reversível no histórico.

#### Scenario: Duplicação de POI existente mantendo estilo e dimensões
- **WHEN** o usuário clica com o botão direito sobre um POI existente (`circulo`, `retangulo` ou `quadrado`) e seleciona `"Duplicar Elemento"`
- **THEN** o sistema SHALL criar um novo POI com `uid` único deslocado ligeiramente do original, copiando sua geometria, dimensões, `cor`, `preenchido` e `tamanho_fonte`, registrando a adição no histórico.

### Requirement: Snap Magnético em Pontos de Interesse Discretos
O Editor de Mapas SHALL reutilizar o motor geométrico puro compartilhado para aplicar *snap* magnético opcional (com indicador visual e suspensão temporária segurando `Alt`) ao criar ou arrastar Pontos de Interesse discretos (`circulo`, `quadrado`, `retangulo` e vértices de `poligono`) próximos a centros de outros POIs ou a nós/segmentos de `LinhaTrajeto` dentro do raio ergonômico em tela, preservando intactos todos os fluxos existentes de edição e `QUndoStack`.

#### Scenario: Arraste de círculo fazendo snap em nó de linha ou outro POI existente
- **WHEN** o usuário arrasta um POI do tipo `circulo` para dentro do raio de *snap* de um nó de `LinhaTrajeto` ou do centro de outro POI sem pressionar `Alt`
- **THEN** o editor exibe o indicador magnético, alinha as coordenadas `(x, y)` exatamente ao ponto alvo e registra a movimentação reversível no histórico ao soltar o mouse

#### Scenario: Suspensão temporária do snap magnético segurando Alt
- **WHEN** o usuário arrasta um POI mantendo a tecla `Alt` pressionada dentro do raio de outro ponto
- **THEN** o editor posiciona o POI exatamente nas coordenadas livres do cursor sem aplicar atração magnética

