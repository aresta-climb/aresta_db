# Delta Specification: `editor-area-principal`

## MODIFIED Requirements

### Requirement: Barra de Ferramentas Lateral (Side Toolbar)
A Side Toolbar SHALL conter ícones premium (via QtAwesome) dispostos verticalmente na lateral esquerda, permitindo alternar entre as visões na ordem: Painel (`fa5s.tachometer-alt`), Dados, Imagens, Mapas, Navegação (quando `--habilitar-navegacao` estiver ativo), Betas, Histórico (oculto) e Traduções (sempre visível por padrão).
- **Dimensões**: SHALL possuir 112px de largura mínima e botões de 100x62px para exibir todos os rótulos (incluindo `"Navegação"`) integralmente sem elisão (`"..."`).
- **Botões**: SHALL possuir margens de 6px nas laterais e no topo.

#### Scenario: Seleção de visão na barra lateral
- **WHEN** o usuário clica em um dos ícones visíveis da barra lateral (Painel, Dados, Imagens, Mapas, Betas, Traduções — e Navegação quando habilitada)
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
- **WHEN** a `JanelaPrincipal` é inicializada sem `--habilitar-navegacao`
- **THEN** a ação lateral `Navegação` MUST iniciar oculta e requisições de foco para `page:navegacao` MUST ser ignoradas sem instanciar seu editor
- **AND** a ação lateral `Traduções` MUST iniciar visível por padrão e requisições de foco para `page:traducoes` MUST abrir e instanciar sob demanda o editor de traduções.
