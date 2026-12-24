## MODIFIED Requirements

### Requirement: Barra de Ferramentas Lateral (Side Toolbar)
A Side Toolbar SHALL conter ícones premium (via QtAwesome) dispostos verticalmente na lateral esquerda, permitindo alternar entre as visões na ordem: Painel (`fa5s.tachometer-alt`), Dados, Imagens, Mapas, Navegação (quando `--habilitar-navegacao` estiver ativo), Betas, Histórico (oculto) e Traduções (quando `--habilitar-traducoes` estiver ativo).
- **Dimensões**: SHALL possuir 112px de largura mínima e botões de 100x62px para exibir todos os rótulos (incluindo `"Navegação"`) integralmente sem elisão (`"..."`).
- **Botões**: SHALL possuir margens de 6px nas laterais e no topo.

#### Scenario: Seleção de visão na barra lateral
- **WHEN** o usuário clica em um dos ícones visíveis da barra lateral (Painel, Dados, Imagens, Mapas, Betas — e Navegação/Traduções quando habilitadas)
- **THEN** o conteúdo da área central SHALL ser atualizado para exibir a visão correspondente.

#### Scenario: Seleção de visão na barra lateral (Painel)
- **WHEN** o usuário clica no ícone de "Painel" na barra lateral
- **THEN** o conteúdo da área central SHALL ser atualizado para exibir o painel de nota de qualidade e tarefas do croqui atual.

#### Scenario: Seleção de visão na barra lateral (Imagens)
- **WHEN** o usuário clica no ícone de "Imagens" na barra lateral
- **THEN** o conteúdo da área central SHALL ser atualizado para exibir o editor de imagens integrado.

#### Scenario: Seleção de visão na barra lateral (Mapas)
- **WHEN** o usuário clica no ícone de "Mapas" na barra lateral
- **THEN** o conteúdo da área central SHALL ser atualizado para exibir o editor de mapas integrado, permitindo a edição visual dos POIs dos mapas do croqui atual.

#### Scenario: Seleção de visão na barra lateral (Navegação)
- **WHEN** `--habilitar-navegacao` está ativo e o usuário clica no ícone de "Navegação" na barra lateral
- **THEN** o conteúdo da área central SHALL ser atualizado para exibir o editor geográfico de navegação do pico (`PaginaNavegacao`).

#### Scenario: Ocultação das abas Navegação e Traduções por padrão
- **WHEN** a `JanelaPrincipal` é inicializada sem `--habilitar-navegacao` e sem `--habilitar-traducoes`
- **THEN** as ações laterais `Navegação` e `Traduções` MUST iniciar ocultas e requisições de foco para `page:navegacao` ou `page:traducoes` MUST ser ignoradas sem instanciar seus editores.

### Requirement: Painel Lateral Direito do Agente de IA e Botão Alternável na Barra Superior
A `JanelaPrincipal` MUST utilizar o ícone de IA clássico (`"ia"` -> `mdi6.creation`) no botão de IA da barra superior e controlar sua operação pela flag `--habilitar-acp`: quando `acp=False` (padrão), o dock `PainelAgenteIa` e o `GerenciadorAgenteIa` NÃO são instanciados e o botão de IA atua como ação simples que abre diretamente o `DialogoConexaoMcp`; quando `acp=True`, a `JanelaPrincipal` integra o painel lateral direito retrátil `PainelAgenteIa` (aberto por padrão no primeiro uso e memorizando a preferência de visibilidade do usuário nas sessões seguintes) controlado pelo botão alternável **`Agente IA`**, mantendo as pílulas de tarefas em segundo plano ancoradas na extrema direita.

#### Scenario: Abertura inicial do painel direito e persistência ao fechar
- **WHEN** `--habilitar-acp` está ativo e o usuário abre a `JanelaPrincipal` pela primeira vez sem preferência prévia salva
- **THEN** o `PainelAgenteIa` inicia visível à direita e o botão `Agente IA` na barra superior aparece marcado com o ícone `"ia"` (`mdi6.creation`)
- **AND** se o usuário clicar no botão `Agente IA` para ocultar o painel, a preferência fechada é persistida e respeitada na próxima abertura da `JanelaPrincipal`

#### Scenario: Unificação do ponto de entrada de IA na toolbar superior
- **WHEN** `--habilitar-acp` está ativo e a `JanelaPrincipal` monta a barra de ferramentas superior
- **THEN** a barra superior exibe apenas o botão alternável `Agente IA` (sem duplicar com um botão separado de MCP), mantendo o diálogo `DialogoConexaoMcp` acessível pelo menu de configurações do `PainelAgenteIa`

#### Scenario: Modo padrão sem ACP abre apenas o diálogo MCP
- **WHEN** a `JanelaPrincipal` e a `TelaDeCarregamento` iniciam com `acp=False` (padrão)
- **THEN** nenhum `GerenciadorAgenteIa` nem `PainelAgenteIa` é instanciado ou aquecido, a `TelaDeCarregamento` oculta o botão **"✨ Criar croqui com IA / a partir de PDF"** mantendo **"Conectar Agente de IA (MCP)..."**, e o botão de IA na toolbar superior da `JanelaPrincipal` (ícone `"ia"` / `mdi6.creation`) não é alternável e abre diretamente o `DialogoConexaoMcp`
