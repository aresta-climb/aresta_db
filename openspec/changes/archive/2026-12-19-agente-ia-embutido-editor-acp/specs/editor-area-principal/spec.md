# Spec Delta

## ADDED Requirements

### Requirement: Painel Lateral Direito do Agente de IA e Botão Alternável na Barra Superior
A `JanelaPrincipal` MUST integrar o painel lateral direito retrátil `PainelAgenteIa` (aberto por padrão no primeiro uso e memorizando a preferência de visibilidade do usuário nas sessões seguintes) controlado por um único botão alternável **`Agente IA`** na barra de ferramentas superior, mantendo as pílulas de tarefas em segundo plano ancoradas na extrema direita.

#### Scenario: Abertura inicial do painel direito e persistência ao fechar
- **WHEN** o usuário abre a `JanelaPrincipal` pela primeira vez sem preferência prévia salva
- **THEN** o `PainelAgenteIa` inicia visível à direita e o botão `Agente IA` na barra superior aparece marcado
- **AND** se o usuário clicar no botão `Agente IA` para ocultar o painel, a preferência fechada é persistida e respeitada na próxima abertura da `JanelaPrincipal`

#### Scenario: Unificação do ponto de entrada de IA na toolbar superior
- **WHEN** a `JanelaPrincipal` monta a barra de ferramentas superior
- **THEN** a barra superior exibe apenas o botão alternável `Agente IA` (sem duplicar com um botão separado de MCP), mantendo o diálogo `DialogoConexaoMcp` acessível pelo menu de configurações do `PainelAgenteIa`
