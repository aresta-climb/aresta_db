## Purpose
Define a estrutura e o comportamento da janela principal do editor de croquis, incluindo as barras de ferramentas e a navegação entre as visões do sistema.
## Requirements
### Requirement: Moldura Principal da Janela
A Janela Principal do editor SHALL ser dividida em três regiões distintas: uma barra de ferramentas superior (Top Toolbar), uma barra de ferramentas lateral esquerda (Side Toolbar) e uma área de conteúdo central. A área central atuará como âncora principal para o Painel de qualidade e os editores de dados, imagens, mapas e navegação.

#### Scenario: Visualização inicial da Janela Principal
- **WHEN** o aplicativo é inicializado após a seleção de um croqui
- **THEN** a janela principal deve ser exibida com as três áreas visíveis e a área central exibindo inicialmente a página de "Painel" (índice 0), apresentando a `nota_qualidade` e as etapas de tarefas do croqui.

### Requirement: Barra de Ferramentas Superior (Top Toolbar)
A Top Toolbar SHALL conter ícones premium (via QtAwesome) para ações globais e um logo de montanha no canto esquerdo.
- **Alinhamento**: SHALL possuir um espaçador inicial de 93px para alinhar o conteúdo com a área central.

#### Scenario: Interação com botão Publicar
- **WHEN** o usuário clica no botão "Publicar" na barra superior
- **THEN** o sistema SHALL:
    1. Verificar se há modificações não salvas (e solicitar salvamento se necessário)
    2. Abrir um diálogo para coletar título e descrição da contribuição
    3. Criar uma branch temporária, enviar as alterações para o fork do usuário e criar um Pull Request no GitHub

#### Scenario: Abrir novo croqui sem modificações
- **WHEN** o usuário clica em "Abrir novo croqui" E não há modificações pendentes
- **THEN** o sistema SHALL fechar a Janela Principal e retornar para a Tela de Carregamento

#### Scenario: Abrir novo croqui com modificações pendentes
- **WHEN** o usuário clica em "Abrir novo croqui" E há modificações não salvas
- **THEN** o sistema SHALL solicitar confirmação de salvamento antes de retornar para a Tela de Carregamento

#### Scenario: Interação com botão Salvar
- **WHEN** o usuário clica no botão "Salvar" na barra superior
- **THEN** o sistema SHALL:
    1. Persistir as alterações na pasta `database` do croqui experimental
    2. Gerar automaticamente os artefatos de saída na pasta `compilado`
    3. Realizar um commit no repositório git local
    4. Exibir uma notificação discreta de sucesso (Toast) no canto inferior direito, sem interromper o fluxo com caixas de diálogo modais.

#### Scenario: Interação com botões Desfazer/Refazer
- **WHEN** o usuário clica em "Desfazer" ou "Refazer"
- **THEN** o sistema SHALL executar a ação correspondente no histórico de comandos do croqui

#### Scenario: Interação com botão Exportar
- **WHEN** o usuário busca a ação de exportação na barra superior
- **THEN** a barra superior SHALL não exibir botão de exportação para formato .croqui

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

### Requirement: Gerenciamento de Croqui Experimental
A Área Principal SHALL carregar os dados do croqui a partir da pasta `<croqui_experimental>/database/` e manter uma instância da mensagem `Croqui` em memória durante a sessão.

#### Scenario: Carregamento automático do croqui
- **WHEN** a Área Principal é carregada
- **THEN** ela SHALL ler o estado atual do croqui da pasta de banco de dados experimental configurada

### Requirement: Contexto Dinâmico da Toolbar Superior
As páginas exibidas na área central SHALL ter a capacidade de adicionar e remover botões específicos de seu contexto na Toolbar Superior antes do espaçador de alinhamento direito, preservando as pílulas de tarefas em segundo plano ancoradas na extrema direita.

#### Scenario: Mudança de contexto limpa botões específicos
- **WHEN** o usuário troca de uma página que adicionou botões para uma página padrão
- **THEN** os botões específicos da página anterior SHALL ser removidos da Toolbar Superior

#### Scenario: Ações contextuais não deslocam pílulas de segundo plano da extrema direita
- **WHEN** uma página adiciona ações contextuais na Toolbar Superior enquanto existem pílulas de tarefas em segundo plano visíveis
- **THEN** as ações contextuais SHALL ser inseridas à esquerda do espaçador expansível direito e as pílulas de tarefas em segundo plano SHALL permanecer fixas na extrema direita da barra.

### Requirement: Carregamento e Escrita de Arquivos Externos
A Área Principal SHALL ler e persistir recursivamente os arquivos externos com a extensão `.md` contidos no diretório `database/` para setores, grupos e arquivos markdown associados.
- **Carregamento**: Ao carregar o croqui, o sistema SHALL varrer as referências de arquivos externos e preencher o campo `conteudo` correspondente em memória. Propriedades estruturadas devem ser extraídas do YAML frontmatter, e a descrição textual extraída do corpo do markdown do arquivo `.md`. O sistema SHALL manter referências estáveis em memória aos objetos de conteúdo para evitar perdas ou instabilidade de referências.
- **Salvamento**: Ao salvar o croqui, o sistema SHALL realizar uma cópia profunda (deep copy) da estrutura do croqui para isolar a gravação e evitar limpar os campos `conteudo` ativos na interface gráfica. O sistema persistirá os arquivos `.md` contendo o YAML frontmatter atualizado e o corpo do markdown correspondente.
- **Renomeação e Exclusão**: Se o nome do arquivo associado for alterado na UI, o sistema SHALL atualizar a referência no arquivo `croqui.yaml`, escrever o novo arquivo físico no disco e excluir com segurança o arquivo físico antigo.

#### Scenario: Carregamento Recursivo de Arquivos Externos
- **WHEN** o croqui é carregado na Janela Principal
- **THEN** o sistema SHALL ler todos os arquivos `.md` referenciados, preenchendo as propriedades estruturadas e o markdown em memória, eliminando a exibição de wrappers vazios.

#### Scenario: Salvamento Seguro e Sincronização
- **WHEN** o usuário clica em "Salvar"
- **THEN** o sistema SHALL:
    1. Realizar cópia profunda do croqui.
    2. Escrever os arquivos externos `.md` atualizados.
    3. Excluir os arquivos antigos que foram renomeados.
    4. Atualizar o `croqui.yaml` com as novas referências.
    5. Manter os objetos de dados em memória intactos e editáveis no editor.

### Requirement: Ciclo de Vida sem Deleções Assíncronas Desnecessárias
A Janela Principal e suas páginas componentes SHALL instanciar exclusivamente os widgets necessários à sua operação, evitando a criação de elementos temporários marcados para deleção tardia (`deleteLater()`).

#### Scenario: Inicialização das páginas de conteúdo sem deleteLater
- **WHEN** a Janela Principal inicializa as páginas de dados, imagens, mapas e betas
- **THEN** cada página filha configura seu layout específico diretamente
- **AND** nenhum widget placeholder temporário é enfileirado para destruição assíncrona no loop de eventos

### Requirement: Fixture de Testes com Teardown Garantido
Os testes automatizados que instanciam a Janela Principal SHALL utilizar fixtures ou gerenciadores de contexto com teardown que garantam a invocação de `close()` e o desmonte ordenado de recursos.

#### Scenario: Teardown ordenado de janelas nos testes de interface
- **WHEN** uma função de teste de Janela Principal é executada
- **THEN** a janela é fornecida via fixture com `yield`
- **AND** ao término do teste, `janela.close()` é chamado obrigatoriamente antes do processamento final de eventos do pytest-qt

### Requirement: Apresentação de Erro no Salvamento com Diálogo Estruturado
Quando o salvamento do croqui falhar durante a persistência em disco ou compilação, a Área Principal SHALL delegar a apresentação para a biblioteca `dialogo_erro_salvamento`, exibindo uma caixa de diálogo informativa estruturada orientando o usuário com linguagem clara e ocultando detalhes técnicos em seção expansível com recurso de cópia.

#### Scenario: Exibição de erro com detalhes técnicos expansíveis
- **WHEN** a tarefa de salvamento emitir falha (`_on_salvar_erro`)
- **THEN** o sistema SHALL exibir uma caixa de diálogo modal com:
    1. Mensagem principal limpa informando que não foi possível concluir o salvamento
    2. Texto explicativo orientando o usuário de que seus dados em tela permanecem seguros
    3. Área de detalhes técnicos acessível através de botão expansível nativo ("Mostrar Detalhes"), contendo o rastreamento completo e registros do compilador
    4. Botão de ação rápida para copiar o conteúdo dos detalhes técnicos para a área de transferência do sistema operacional.

#### Scenario: Mensagem sem atribuição indevida a estruturas em progresso
- **WHEN** ocorrer um erro de compilação durante o salvamento
- **THEN** a mensagem principal e orientativa da caixa de diálogo não SHALL culpar a existência de picos, grupos ou setores vazios ou incompletos, tratando estruturas em progresso como estados normais do editor.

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

### Requirement: Hidratação e Salvamento Externo de Mapas de Navegação YAML
A Área Principal SHALL ler e persistir recursivamente os wrappers `ONEOF_CONTEUDO` em `.yaml` referenciados por `Pico.mapa_navegacao` (`mapa_navegacao.yaml` e cache topográfico `base_navegacao.yaml`), hidratando `conteudo` em memória ao abrir e mantendo apenas o `caminho` relativo em `croqui.yaml` ao salvar.

#### Scenario: Carregamento e salvamento de mapa_navegacao.yaml sem mutar objetos em tela
- **WHEN** um croqui contendo `mapa_navegacao: { caminho: mapa_navegacao.yaml }` é aberto, editado e salvo na Janela Principal
- **THEN** o editor hidrata `pico.mapa_navegacao.conteudo` na abertura e grava `mapa_navegacao.yaml` por cópia profunda no salvamento mantendo o estado em memória intacto

### Requirement: Coordenação de Janelas em Segundo Plano e Pílulas na Barra Superior
Cada instância de `JanelaPrincipal` SHALL coordenar de forma isolada suas janelas independentes de processamento em segundo plano (como Coleta de Betas e Geração de Mapa de Pontos Rodoviários), garantindo instância única por chave de tarefa dentro daquele croqui, exibindo pílulas clicáveis de status no canto direito da `toolbar_superior` e encerrando cooperativamente todas as janelas e threads filhas ao fechar a `JanelaPrincipal` ou recarregar outro croqui.

#### Scenario: Instância única por tarefa dentro da mesma JanelaPrincipal e isolamento entre croquis
- **WHEN** uma tarefa em segundo plano já possui janela aberta em uma `JanelaPrincipal` e o usuário aciona novamente o ponto de entrada da mesma tarefa naquele croqui
- **THEN** o sistema SHALL restaurar e trazer para frente a janela existente (`showNormal`, `raise_` e `activateWindow`) sem iniciar uma segunda execução concorrente, mantendo independentes eventuais janelas de outros croquis abertos em outras instâncias de `JanelaPrincipal`.

#### Scenario: Atualização em tempo real e foco pela pílula na Barra Superior
- **WHEN** uma janela de tarefa em segundo plano é aberta ou emite progresso na `JanelaPrincipal`
- **THEN** a `toolbar_superior` SHALL exibir à direita uma pílula clicável correspondente atualizando o estado/progresso em tempo real e, ao ser clicada pelo usuário em qualquer aba do editor, SHALL restaurar e trazer a respectiva janela secundária para o primeiro plano.

#### Scenario: Persistência do aviso na pílula após conclusão ou falha até o fechamento da janela
- **WHEN** uma tarefa em segundo plano conclui com sucesso ou falha com erro
- **THEN** a `JanelaPrincipal` SHALL disparar imediatamente um `NotificacaoToast` informativo e manter a pílula visível na `toolbar_superior` no estado concluído ou de alerta até que o usuário feche explicitamente a janela secundária correspondente (pelo botão `"Fechar"` ou pelo botão de fechar da moldura).

#### Scenario: Adiamento seguro de mutações em segundo plano durante salvamento ativo
- **WHEN** um lote ou resultado de tarefa em segundo plano fica pronto enquanto a `JanelaPrincipal` está executando um salvamento assíncrono (`_salvando == True`)
- **THEN** o coordenador SHALL reter a mutação em memória na thread principal e aplicá-la imediatamente após o sinal `salvamento_finalizado`, evitando sobrescrita pelo recarregamento pós-salvamento sem bloquear a interface.

#### Scenario: Encerramento limpo de janelas secundárias ao fechar o croqui
- **WHEN** a `JanelaPrincipal` é fechada ou recarrega outro croqui
- **THEN** o sistema SHALL solicitar cancelamento cooperativo às threads em segundo plano vinculadas àquela janela, aguardar seu término limitado e fechar suas janelas secundárias top-level para não manter o processo ativo indevidamente.

### Requirement: Isolamento do Histórico Global ao Recarregar Croqui
Ao carregar ou recarregar um croqui na Janela Principal substituindo a instância ativa do modelo de dados, o sistema SHALL limpar incondicionalmente a pilha global de desfazer/refazer mesmo quando o workspace ativo não fornecer um gerenciador de diário transacional.

#### Scenario: Limpeza de comandos órfãos ao recarregar croqui sem diário associado
- **WHEN** o usuário realiza edições em um croqui aberto em um workspace sem gerenciador de diário (`None`) e um novo carregamento de croqui é executado na mesma Janela Principal
- **THEN** a pilha global de histórico SHALL ser limpa e zerada, garantindo que nenhum comando referenciando a instância anterior do modelo permaneça disponível para Desfazer ou Refazer.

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



