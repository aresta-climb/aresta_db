## MODIFIED Requirements

### Requirement: Painel Lateral Direito do Agente de IA e Botão Alternável na Barra Superior
A `JanelaPrincipal` MUST usar o ícone `"ia"` (`mdi6.creation`) na barra superior e obedecer à flag `--habilitar-acp`: com `acp=False` (padrão), não instancia `PainelAgenteIa` nem `GerenciadorAgenteIa` e abre `DialogoConexaoMcp`; com `acp=True`, integra o dock direito retrátil `PainelAgenteIa` (com abas **`Chat no Editor`** e **`Agente Externo (MCP)`**) controlado pelo botão alternável **`Agente IA`**, preservando as pílulas de background à direita.

#### Scenario: Abertura inicial do painel direito e persistência ao fechar
- **WHEN** `--habilitar-acp` está ativo e o usuário abre a `JanelaPrincipal` pela primeira vez sem preferência prévia salva
- **THEN** o `PainelAgenteIa` inicia visível à direita e o botão `Agente IA` na barra superior aparece marcado com o ícone `"ia"` (`mdi6.creation`)
- **AND** se o usuário clicar no botão `Agente IA` para ocultar o painel, a preferência fechada é persistida e respeitada na próxima abertura da `JanelaPrincipal`

#### Scenario: Unificação do ponto de entrada de IA na toolbar superior
- **WHEN** `--habilitar-acp` está ativo e a `JanelaPrincipal` monta a barra de ferramentas superior
- **THEN** a barra superior exibe apenas o botão alternável `Agente IA` (sem duplicar com um botão separado de MCP), oferecendo acesso direto à aba **`Agente Externo (MCP)`** embutida no próprio `PainelAgenteIa` (inclusive pelo menu `⚙`)

#### Scenario: Modo padrão sem ACP abre apenas o diálogo MCP
- **WHEN** a `JanelaPrincipal` e a `TelaDeCarregamento` iniciam com `acp=False` (padrão)
- **THEN** nenhum `GerenciadorAgenteIa` nem `PainelAgenteIa` é instanciado ou aquecido, a `TelaDeCarregamento` oculta o botão alternável **`Assistente de IA`** mantendo **"Conectar Agente de IA (MCP)..."**, e o botão de IA na toolbar superior da `JanelaPrincipal` (ícone `"ia"` / `mdi6.creation`) não é alternável e abre diretamente o `DialogoConexaoMcp`
