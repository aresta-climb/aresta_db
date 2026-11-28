# Spec Delta

## MODIFIED Requirements

### Requirement: Moldura Principal da Janela
A Janela Principal do editor SHALL ser dividida em três regiões distintas: uma barra de ferramentas superior (Top Toolbar), uma barra de ferramentas lateral esquerda (Side Toolbar) e uma área de conteúdo central. A área central atuará como âncora principal para o Painel de qualidade e os editores de dados, imagens, mapas e navegação.

#### Scenario: Visualização inicial da Janela Principal
- **WHEN** o aplicativo é inicializado após a seleção de um croqui
- **THEN** a janela principal deve ser exibida com as três áreas visíveis e a área central exibindo inicialmente a página de "Painel" (índice 0), apresentando a `nota_qualidade` e as etapas de tarefas do croqui.

### Requirement: Barra de Ferramentas Lateral (Side Toolbar)
A Side Toolbar SHALL conter ícones premium (via QtAwesome) dispostos verticalmente na lateral esquerda, permitindo alternar entre as visões na ordem: Painel (`fa5s.tachometer-alt`), Dados, Imagens, Mapas, Navegação, Betas e Histórico.
- **Dimensões**: SHALL possuir 82px de largura total.
- **Botões**: SHALL possuir margens de 6px em todos os lados.

#### Scenario: Seleção de visão na barra lateral
- **WHEN** o usuário clica em um dos ícones da barra lateral (Painel, Dados, Imagens, Mapas, Navegação, Betas ou Histórico)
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
- **WHEN** o usuário clica no ícone de "Navegação" na barra lateral
- **THEN** o conteúdo da área central SHALL ser atualizado para exibir o editor geográfico de navegação do pico (`PaginaNavegacao`).

### Requirement: Carregamento Sob Demanda das Visões Secundárias da Janela Principal
A Janela Principal SHALL abrir na aba inicial ("Painel") reutilizando dados pré-carregados quando fornecidos, instanciando sob demanda (*lazy loading*) os componentes pesados das abas secundárias (**Dados**, **Imagens**, **Mapas**, **Navegação** e **Betas**) apenas quando o usuário navegar até elas ou quando uma ação de foco/MCP exigir acesso direto, e iniciando o servidor MCP sem bloquear a thread principal.

#### Scenario: Acesso inicial com página de Dados ativa
- **WHEN** a `JanelaPrincipal` é exibida inicialmente com a visão inicial ("Painel") selecionada
- **THEN** os componentes pesados das abas secundárias (`WidgetEditorDados`, `WidgetEditorImagens`, `WidgetEditorMapas`, `WidgetEditorNavegacao` e `PainelCuradoria`) NÃO SHALL ser instanciados nem decodificar imagens na abertura inicial
- **AND** se um pacote de croqui pré-carregado com `ResultadoNotaQualidade` for fornecido, o painel inicial SHALL renderizar diretamente sem reexecutar I/O de disco nem `git rev-parse` na thread de UI
- **AND** caso existam alterações pendentes de recuperação no diário (`diario_pendente.bin`), o `DialogoRecuperacaoSessao` SHALL ser exibido somente após a `JanelaPrincipal` já estar visível na tela com seu ícone aplicado.

#### Scenario: Navegação para a visão de Mapas
- **WHEN** o usuário clica no ícone "Dados", "Imagens", "Mapas" ou "Betas" na barra lateral pela primeira vez, ou quando uma navegação de contexto/ferramenta MCP solicita o widget daquela página
- **THEN** a página correspondente SHALL instanciar seu editor sob demanda, hidratá-lo com o `CroquiModel` e `CroquiController` ativos e integrá-lo imediatamente à visualização.

#### Scenario: Navegação para a visão de Navegação
- **WHEN** o usuário clica no ícone "Navegação" na barra lateral pela primeira vez
- **THEN** a página de Navegação SHALL instanciar o componente do editor de navegação sob demanda e integrá-lo à visualização.

#### Scenario: Partida não-bloqueante do ServidorMCP na abertura da janela
- **WHEN** a `JanelaPrincipal` inicializa o `ServidorMCP` com `iniciar_rede=True` durante a abertura da janela
- **THEN** o catálogo de ferramentas do croqui MUST ser registrado uma única vez por carregamento e o servidor Uvicorn MUST vincular o socket/gravar a sessão imediatamente e iniciar sua thread em segundo plano sem bloquear a thread de UI em loops de espera (`sleep`).

## ADDED Requirements

### Requirement: Hidratação e Salvamento Externo de Mapas de Navegação YAML
A Área Principal SHALL ler e persistir recursivamente os wrappers `ONEOF_CONTEUDO` em `.yaml` referenciados por `Pico.mapa_navegacao` (`mapa_navegacao.yaml` e cache topográfico `base_navegacao.yaml`), hidratando `conteudo` em memória ao abrir e mantendo apenas o `caminho` relativo em `croqui.yaml` ao salvar.

#### Scenario: Carregamento e salvamento de mapa_navegacao.yaml sem mutar objetos em tela
- **WHEN** um croqui contendo `mapa_navegacao: { caminho: mapa_navegacao.yaml }` é aberto, editado e salvo na Janela Principal
- **THEN** o editor hidrata `pico.mapa_navegacao.conteudo` na abertura e grava `mapa_navegacao.yaml` por cópia profunda no salvamento mantendo o estado em memória intacto
