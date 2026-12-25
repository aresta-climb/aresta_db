# editor-controle-mcp Specification

## Purpose

Permite que agentes autônomos e assistentes de inteligência artificial controlem e inspecionem o Editor Aresta em tempo real por meio do protocolo padronizado Model Context Protocol (MCP), com suporte a transporte híbrido (SSE e stdio), endereçamento por UID estável, despacho thread-safe, validação defensiva estrita, introspecção de schema Protobuf e skills, e rastreabilidade total via histórico.

## Requirements

### Requirement: Servidor MCP Integrado com Transporte Híbrido e Instruções de Handshake
O Editor Aresta MUST disponibilizar um servidor local compatível com a especificação Model Context Protocol (MCP), operando em loopback (`127.0.0.1`) na porta padrão `27378` (com fallback automático para portas livres e registro em `mcp_sessao.json` no diretório base multiplataforma). O retorno do método `initialize` MUST incluir o campo `instructions` orientando o agente a consultar o esquema Protobuf e as *skills* disponíveis. O sistema MUST também disponibilizar uma ponte de terminal (`editor.mcp.bridge`) operando via `stdio` que repassa mensagens JSON-RPC ao servidor local.

#### Scenario: Inicialização e conexão na porta padrão ou fallback com instruções
- **WHEN** o Editor Aresta é inicializado e um cliente MCP envia `initialize`
- **THEN** o servidor HTTP local responde em `127.0.0.1` na porta ativa (gravada em `mcp_sessao.json`) incluindo `instructions` com orientação de uso de `aresta_obter_esquema_proto`, `aresta_listar_skills` e endereçamento por `UID`

#### Scenario: Conexão via ponte stdio para clientes baseados em subprocesso
- **WHEN** um agente externo (como Antigravity, Codex ou Claude Desktop) executa `python -m editor.mcp.bridge` via `stdio`
- **THEN** a ponte descobre a porta ativa do editor e repassa mensagens JSON-RPC de forma bidirecional e transparente

### Requirement: Diálogo de Conexão de Agentes na Interface
O Editor Aresta MUST disponibilizar a configuração de agentes externos MCP via componente reutilizável `WidgetConexaoMcp`: no `DialogoConexaoMcp` clássico quando `--habilitar-acp` estiver desativada, e embutido na aba **`Agente Externo (MCP)`** do painel lateral unificado (`WidgetPainelAgenteIa`, com grade 2×2 para os assistentes) quando `--habilitar-acp` estiver ativa.

#### Scenario: Cópia de configuração de agente em um clique
- **WHEN** o usuário abre o `DialogoConexaoMcp` (com `--habilitar-acp=False`) ou a aba **`Agente Externo (MCP)`** no painel lateral (com `--habilitar-acp=True`) e aciona o botão de Antigravity, Codex, Claude Desktop ou Cursor
- **THEN** o sistema copia para a área de transferência o bloco de configuração formatado com os caminhos e a porta correspondentes ao ambiente em execução

#### Scenario: Acesso ao diálogo MCP externo a partir do painel do Agente na JanelaPrincipal
- **WHEN** o usuário seleciona a aba **`Agente Externo (MCP)`** ou aciona o atalho equivalente no menu de configurações do `PainelAgenteIa` na `JanelaPrincipal`
- **THEN** o Editor garante que o servidor MCP está ativo e exibe o `WidgetConexaoMcp` embutido com a porta da sessão primária ativa e os snippets copiáveis para agentes externos, sem sobrepor diálogo modal

#### Scenario: Priorização da porta primária ativa em múltiplas janelas abertas
- **WHEN** existem múltiplas janelas do Editor Aresta abertas (`27378` como sessão primária em `mcp_sessao.json` e `27379` como janela secundária) e o usuário abre `Conectar Agente de IA (MCP)` a partir da janela secundária ou da `TelaDeCarregamento`
- **THEN** o componente MUST exibir e copiar a URL da porta da sessão primária ativa (`mcp_sessao.json`), recorrendo à porta local apenas quando não existir sessão primária registrada

### Requirement: Despacho Thread-Safe Qt e Blindagem do Histórico contra Comandos Inválidos
Toda requisição de execução de ferramenta recebida pelo servidor MCP que envolva consulta ou alteração do estado da aplicação (`CroquiModel`, `IndiceUidsModel`, `QUndoStack` ou widgets da interface) MUST ser despachada para a thread principal da interface gráfica do PySide6. O `GerenciadorHistorico` MUST registrar seu slot `_on_index_changed` com `@Slot(int)` e proteger `__getattr__` contra atributos privados/internos. O `CmdAlterarCampo` MUST validar os tipos e rejeitar campos `repeated` sem índice no `__init__` antes de qualquer empilhamento em `QUndoStack`. Para evitar *split-brain* entre cliente MCP e histórico local, o `DespachanteQt` MUST distinguir o tempo limite de espera na fila (`timeout`) do tempo limite máximo de conclusão (`timeout_execucao`): se `timeout` expirar e `futuro.cancel()` retornar `True` (tarefa ainda pendente na fila), MUST cancelar e lançar `TimeoutError` sem mutar o modelo; se `futuro.cancel()` retornar `False` porque a execução já iniciou na thread principal do Qt, MUST aguardar até `timeout_execucao` para retornar o resultado real cometido.

#### Scenario: Execução de comando a partir da thread do servidor MCP
- **WHEN** o cliente MCP invoca uma ferramenta de mutação enquanto o loop de eventos Qt está ativo na thread principal
- **THEN** o despachante encaminha a ação para a thread da GUI via eventos Qt, executa a ação com segurança e retorna o resultado sem travamento ou condições de corrida

#### Scenario: Rejeição fail-fast de campo repeated sem índice ou tipo inválido antes do QUndoStack
- **WHEN** o cliente MCP ou chamador tenta alterar um campo `repeated` sem especificar `.indice` em `CmdAlterarCampo` (ex: `campo="creditos"`) ou envia um valor incompatível com o `FieldDescriptor`
- **THEN** a exceção `ValueError` ou `TypeError` é lançada durante a instanciação do comando antes de `QUndoStack.push`, nenhum comando é empilhado no histórico e o servidor MCP retorna `isError: True` com mensagem descritiva

#### Scenario: Cancelamento limpo quando a fila Qt está bloqueada antes de iniciar a tarefa
- **WHEN** o `DespachanteQt` enfileira uma tarefa que ainda está pendente na fila quando `timeout` expira
- **THEN** `futuro.cancel()` retorna `True`, o despachante lança `TimeoutError` imediatamente e a função nunca é executada quando o loop Qt drena a fila posteriormente

#### Scenario: Prevenção de split-brain quando a execução já iniciou na thread principal do Qt
- **WHEN** uma tarefa já iniciou sua execução na thread principal do Qt, ultrapassa o `timeout` de enfileiramento, mas conclui dentro de `timeout_execucao`
- **THEN** o `DespachanteQt` identifica que `futuro.cancel()` retornou `False`, aguarda a conclusão até `timeout_execucao` e retorna o resultado real cometido sem emitir falso `TimeoutError`

### Requirement: Catálogo de Ferramentas MCP Canônicas via Controllers e Coerção JSON-Protobuf
O servidor MCP MUST expor ferramentas mapeadas à interface canônica de `CroquiController` e `MapasController`, aceitando endereçamento híbrido por `UID` universal (`IndiceUidsModel`), `<uid>.<subcaminho>` ou caminho posicional. A ferramenta `aresta_alterar_campo` MUST suportar tanto a alteração de um único campo quanto de um dicionário `campos` em lote (agrupado internamente em um `CmdMacro` pelo `CroquiController`), convertendo automaticamente dicionários JSON em submensagens Protobuf (ou variantes `oneof`), nomes de `Enum` em seus valores inteiros correspondentes, e listas JSON em substituição declarativa completa de campos `repeated` (removendo itens anteriores e adicionando os novos dentro do mesmo `CmdMacro`, preservando `uid`s fornecidos e gerando NanoIDs para novos itens). O servidor MCP MUST NOT expor ferramentas manuais de abertura/fechamento de macro (`iniciar_macro`/`finalizar_macro`) nem ferramentas de desfazer/refazer (`aresta_desfazer`/`aresta_refazer`).

#### Scenario: Alteração unificada de campo primitivo, indexado, oneof, submensagem ou enum por nome
- **WHEN** o cliente MCP chama `aresta_alterar_campo` informando o `alvo` (UID ou caminho) e um `campo` + `valor` (seja primitivo, `campo.0`, variante `oneof` como `via_esportiva`, submensagem como `dict` ou `Enum` por string como `"BR_7A"`)
- **THEN** a camada MCP converte o JSON para o tipo Protobuf correspondente, despacha via `CroquiController.alterar_campo` executando `CmdAlterarCampo` no histórico e retorna o estado atualizado

#### Scenario: Alteração atômica de múltiplos campos em lote no mesmo alvo
- **WHEN** o cliente MCP chama `aresta_alterar_campo` informando `alvo` (ex: `UID` de um `Setor` ou `Mapa`) e um dicionário `campos` contendo campos escalares e listas `repeated` (ex: `escaladas`, `mapas` ou `pontos_de_interesse`)
- **THEN** o `CroquiController` valida todos os campos e itens previamente e empilha um único `CmdMacro` contendo os respectivos `CmdAlterarCampo`, `CmdRemoverRepeated` e `CmdAdicionarRepeated`, substituindo a subárvore inteira de forma atômica e preservando `uid`s existentes

#### Scenario: Adição e remoção em coleção repeated com geração de UID e retorno de tamanho
- **WHEN** o cliente MCP chama `aresta_adicionar_repeated` ou `aresta_remover_repeated`
- **THEN** o item é inserido (com `uid` NanoID válido gerado imediatamente) ou removido, e a resposta retorna o `uid`, o `caminho`, o `indice` e o `tamanho` atualizado da coleção

#### Scenario: Operações de mapas e imagens encapsuladas no Controller
- **WHEN** o cliente MCP invoca ferramentas de migração de setor, alteração de imagem/markdown ou vinculação de referências em mapas
- **THEN** o `CroquiController` ou `MapasController` executa os comandos canônicos (`CmdAlterarImagem`, `CmdAlterarAnexo`, `CmdAlterarCampo`, `CmdAdicionarRepeated`, `CmdRemoverRepeated`) agrupados em `CmdMacro` quando aplicável, preservando referências por `alvo_uid` e `pontos_uids`

### Requirement: Ferramentas de Visão, Inspeção de Coleções Repeated e Conhecimento (Proto e Skills)
O servidor MCP MUST disponibilizar ferramentas que permitam ao agente:
1. Capturar o viewport gráfico ativo (`aresta_capturar_canvas`) em PNG Base64;
2. Inspecionar a árvore ou qualquer sub-alvo/campo (`aresta_obter_arvore`), incluindo o tamanho explícito de todas as coleções `repeated` (`tamanhos_repeated`) e a leitura direta de campos `repeated` sem erro de serialização;
3. Consultar o esquema Protobuf `croqui.proto` e a estrutura detalhada de mensagens/enums com comentários de documentação (`aresta_obter_esquema_proto`);
4. Listar e ler as *skills* do repositório (`aresta_listar_skills` e `aresta_ler_skill`).

#### Scenario: Captura de tela do canvas ativo
- **WHEN** o cliente MCP invoca a ferramenta `aresta_capturar_canvas`
- **THEN** o sistema captura o frame renderizado do viewport solicitado e retorna o bloco de imagem codificado em PNG Base64 compatível com modelos multimodais

#### Scenario: Inspeção de mensagem com tamanhos de coleções repeated e leitura direta de campo repeated
- **WHEN** o cliente MCP consulta `aresta_obter_arvore` informando um `alvo` (e opcionalmente um `campo`, inclusive uma lista `repeated`)
- **THEN** o sistema retorna os dados em JSON junto ao mapa `tamanhos_repeated` (informando o comprimento atual de cada coleção `repeated` da mensagem, mesmo quando `0`) ou, se `campo` for uma coleção `repeated`, retorna `{"tamanho": N, "itens": [...]}`

#### Scenario: Consulta ao esquema Protobuf e às skills do domínio
- **WHEN** o cliente MCP invoca `aresta_obter_esquema_proto` (com ou sem `tipo_mensagem`), `aresta_listar_skills` ou `aresta_ler_skill`
- **THEN** o sistema retorna a definição estruturada de campos, tipos, `oneofs`, valores de `Enum` e docstrings do `croqui.proto`, ou a lista e o conteúdo completo das *skills* orientadas ao uso do MCP

### Requirement: Controle do Ciclo de Vida do Projeto e Workspace
O servidor MCP MUST disponibilizar ferramentas para consultar o status do workspace (`aresta_status_workspace`), disparar a compilação e validação do croqui (`aresta_compilar`), focar elementos na interface (`aresta_focar_elemento`) e salvar no disco (`aresta_salvar`), sem expor comandos de desfazer/refazer aos agentes.

#### Scenario: Validação e compilação do croqui
- **WHEN** o cliente MCP chama a ferramenta `aresta_compilar`
- **THEN** o compilador do Aresta é executado sobre o estado atual e retorna o status de sucesso junto à lista estruturada de erros ou advertências

#### Scenario: Foco por UID e sincronização visual da interface
- **WHEN** o cliente MCP invoca `aresta_focar_elemento` passando o `uid` ou caminho de um setor, grupo, escalada ou mapa
- **THEN** a interface gráfica do editor seleciona e destaca visualmente o elemento correspondente para o usuário

### Requirement: Ativação na Tela de Seleção, Gestão de Croquis e Guarda sem Croqui Aberto
O servidor MCP primário MUST iniciar na `TelaDeCarregamento` e permanecer ativo na mesma porta durante toda a sessão (sem `processEvents`), expondo `aresta_listar_croquis`, `aresta_abrir_croqui_existente`, `aresta_importar_croqui_oficial`, `aresta_criar_novo_croqui` e `aresta_particionar_pdf_croqui` (pré-alocando esqueletos em `paginas.<secao>.subpaginas`, `Setor`, `Grupo` e `ColecaoDeMapas`), com guarda defensiva sem croqui aberto.

#### Scenario: Listagem de croquis abertos, em andamento e oficiais sem croqui aberto
- **WHEN** o Editor Aresta está na `TelaDeCarregamento` (sem croqui aberto) e o cliente MCP chama `aresta_listar_croquis`
- **THEN** o servidor já ativo responde imediatamente com as listas `abertos` (`[]`), `experimentais` (rascunhos locais) e `oficiais` (repositório de produção filtrável por `filtro`)

#### Scenario: Abertura ou criação de croqui a partir da Tela de Carregamento
- **WHEN** o Editor Aresta está na `TelaDeCarregamento` (com o servidor MCP ativo na porta primária) e o usuário pela interface gráfica ou o cliente MCP abre, importa ou cria um croqui
- **THEN** o aplicativo fecha a `TelaDeCarregamento`, abre a `JanelaPrincipal` reutilizando a mesma instância e porta do `ServidorMCP` (sem reiniciar o servidor HTTP nem derrubar conexões ativas), atualiza o estado para `croqui_aberto=True` com o `id_croqui` carregado e registra as ferramentas de edição do croqui

#### Scenario: Retorno à Tela de Carregamento preservando o Servidor MCP ativo
- **WHEN** o usuário aciona "Abrir Novo" na `JanelaPrincipal` para voltar à `TelaDeCarregamento`
- **THEN** a `JanelaPrincipal` fecha sem encerrar o `ServidorMCP` compartilhado, que volta ao estado `croqui_aberto=False` na mesma porta e continua respondendo às ferramentas globais de gestão de croquis

#### Scenario: Guarda defensiva ao chamar ferramentas de edição sem croqui aberto
- **WHEN** nenhum croqui está aberto no Editor Aresta e o cliente MCP chama uma ferramenta dependente de modelo (como `aresta_obter_arvore`, `aresta_alterar_campo`, `aresta_renderizar_mapa`, `aresta_compilar` ou `aresta_salvar`)
- **THEN** o servidor MCP retorna `isError: True` com mensagem orientando a usar `aresta_listar_croquis` e uma das ferramentas de abertura/criação de croqui

#### Scenario: Particionamento de PDF e pré-alocação de esqueletos com UIDs no croqui
- **WHEN** o cliente MCP chama `aresta_particionar_pdf_croqui` informando `caminho_pdf` e o dicionário `partes` em um croqui aberto
- **THEN** o sistema extrai os sub-PDFs, imagens `.webp` e metadados vetoriais via `PyMuPDF`, cria na árvore Protobuf os esqueletos ausentes (`PaginaTexto` em `paginas.regras.subpaginas`/`paginas.explorar.subpaginas`/`paginas.comunidade.subpaginas`, `Setor`, `Grupo`, `ColecaoDeMapas`) com `UID`s NanoID válidos (preservando os `UID`s existentes em caso de atualização) e retorna o mapeamento `parte -> {uid, caminho_pdf, imagens}`

### Requirement: Suporte a Múltiplas Janelas por Croqui e Roteamento Proxy MCP
O Editor Aresta MUST substituir a trava global de instância única por uma trava escopada por croqui (`ArestaEditorCroqui_<id_croqui>`), permitindo múltiplas janelas abertas simultaneamente em croquis distintos. Cada instância MUST registrar sua porta e `id_croqui` em `mcp_sessoes.json`, preservando atomicamente a sessão primária ativa em `mcp_sessao.json` enquanto o processo primário permanecer ativo. O servidor MCP na porta principal `27378` MUST aceitar o parâmetro opcional `id_croqui` em todas as ferramentas de croqui e encaminhar transparentemente via proxy local as chamadas destinadas a outras janelas abertas.

#### Scenario: Abertura de um segundo croqui enquanto outro já está aberto
- **WHEN** a Janela #1 já está aberta com o croqui `"A"` e o cliente MCP chama `aresta_abrir_croqui_existente`, `aresta_importar_croqui_oficial` ou `aresta_criar_novo_croqui` para um croqui `"B"` diferente de `"A"`
- **THEN** a Janela #1 permanece aberta com `"A"`, uma nova janela independente é aberta para `"B"`, registrada em `mcp_sessoes.json`, e seus dados são retornados ao cliente

#### Scenario: Tentativa de abrir novamente um croqui que já está aberto
- **WHEN** o croqui `"A"` já está aberto em uma janela ativa e o cliente MCP ou o usuário solicita abrir `"A"` novamente
- **THEN** o sistema não cria uma segunda janela duplicada, ativa a janela existente de `"A"` e retorna os dados da sessão já aberta

#### Scenario: Roteamento proxy transparente por id_croqui na porta 27378
- **WHEN** há múltiplas janelas abertas (`"A"` na porta `27378` e `"B"` na porta `27379`) e o cliente MCP envia uma chamada na porta `27378` informando `id_croqui="B"`
- **THEN** o servidor na porta `27378` encaminha a requisição JSON-RPC para a porta `27379` e retorna a resposta ao cliente; se `id_croqui` for omitido havendo mais de um croqui aberto, retorna erro listando os `id_croqui` abertos

#### Scenario: Preservação da sessão primária em mcp_sessao.json com múltiplos processos ativos
- **WHEN** um segundo processo do editor inicia seu servidor MCP em uma porta secundária (`27379+`) enquanto o processo primário (`27378`) continua registrado e ativo em `mcp_sessoes.json`
- **THEN** o arquivo `mcp_sessoes.json` passa a listar ambas as sessões de forma atômica sob lock e `mcp_sessao.json` continua apontando para a sessão primária ativa até que ela seja encerrada

### Requirement: Renderização de Mapa com Grade Métrica e Recortes de POIs em Lista Intercalada
O servidor MCP MUST disponibilizar a ferramenta `aresta_renderizar_mapa` para inspecionar mapas sem dependência de `PaddleOCR`. A ferramenta MUST retornar uma sequência intercalada de blocos `[Texto, Imagem]` no array `content`: primeiro o bloco de texto com metadados (`largura`, `altura`, candidatos vetoriais extraídos pelo `PyMuPDF`) seguido da imagem completa do mapa com grade métrica semitransparente (`100px`), réguas graduadas nas bordas (`X`/`Y`) e POIs atuais desenhados em vermelho; em seguida, pares `[Texto, Imagem]` para cada POI com seu `uid`, `rotulo`, coordenadas atuais e o recorte ampliado (`120x120px`) com mira central `(0,0)` e eixos relativos (`-50px` a `+50px`).

#### Scenario: Renderização de mapa com grade métrica e recortes individuais de POIs
- **WHEN** o cliente MCP chama `aresta_renderizar_mapa` passando o `alvo` de um `Mapa` que possui pontos de interesse
- **THEN** a resposta MCP retorna múltiplos itens intercalados de texto e imagem PNG Base64, começando pela visão geral com grade/réguas e seguindo com um par `[Texto descritivo do POI, Imagem de recorte com mira relativa]` para cada ponto de interesse

### Requirement: Migração Atômica de Escalada entre Setores via MCP
O servidor MCP MUST disponibilizar a ferramenta `aresta_migrar_escalada` para mover uma `Escalada` de um `Setor` de origem para um `Setor` de destino em um único `CmdMacro`, resolvendo automaticamente o setor e o índice de origem a partir de `alvo_escalada` (UID ou caminho), preservando o `uid` da escalada, suas imagens em RAM e suas referências em mapas, e reindexando `IndiceUidsModel`.

#### Scenario: Migração de escalada entre setores informando apenas UID da escalada e UID do setor de destino
- **WHEN** o cliente MCP chama `aresta_migrar_escalada` informando `alvo_escalada` (UID da escalada) e `alvo_setor_destino` (UID ou caminho do setor de destino, com `indice_destino` opcional)
- **THEN** o servidor localiza automaticamente o setor de origem e o índice atual da escalada, executa `CroquiController.migrar_escalada` empilhando um único `CmdMacro` (`CmdRemoverRepeated` + `CmdAdicionarRepeated`), atualiza `IndiceUidsModel` e retorna `uid`, `setor_origem`, `indice_origem`, `setor_destino` e `indice_destino`

#### Scenario: Rejeição defensiva ao migrar alvo que não é uma Escalada ou setor inválido
- **WHEN** o cliente MCP chama `aresta_migrar_escalada` passando um `alvo_escalada` inexistente ou que não pertença à coleção `escaladas` de um `Setor`, ou um `alvo_setor_destino` inválido
- **THEN** o servidor MCP lança erro antes de empilhar qualquer comando na `QUndoStack` e retorna `isError: True` com mensagem descritiva

### Requirement: Alteração Multi-Alvo em Lote via MCP
O servidor MCP MUST disponibilizar a ferramenta `aresta_alterar_em_lote` que recebe uma lista não vazia `operacoes` (onde cada item define `alvo` e `campo`/`valor` ou `campos`), valida e coage todos os alvos e valores previamente (*fail-fast*) e despacha todas as mutações em um único `CmdMacro` atômico na pilha de histórico.

#### Scenario: Atualização atômica de múltiplas entidades distintas em uma única chamada MCP
- **WHEN** o cliente MCP chama `aresta_alterar_em_lote` passando `operacoes` com alterações em múltiplos `UID`s ou caminhos (incluindo campos primitivos, enums por nome, variantes `oneof`, submensagens e listas `repeated`)
- **THEN** o servidor coage todos os valores para seus tipos Protobuf, empilha um único `CmdMacro` via `CroquiController.alterar_em_lote`, reindexa `IndiceUidsModel` ao final e retorna a quantidade total de operações e alvos alterados, permitindo reverter todo o lote com um único `undo()`

#### Scenario: Atomicidade fail-fast quando uma operação do lote é inválida
- **WHEN** o cliente MCP chama `aresta_alterar_em_lote` com uma lista `operacoes` na qual qualquer item possui `alvo` inexistente, campo desconhecido ou valor incompatível com o `FieldDescriptor`
- **THEN** a chamada falha antes de executar ou empilhar qualquer subcomando na `QUndoStack`, mantendo o `CroquiModel` integralmente inalterado

### Requirement: Omissão de Extensões e Campos Protobuf Invisíveis na Árvore e no Esquema MCP
As ferramentas `aresta_obter_arvore` e `aresta_obter_esquema_proto` MUST omitir chaves de extensão Protobuf iniciadas por `"[aresta."` (como `ext_metadados_arquivo`), todos os campos marcados no `croqui.proto` com `(aresta.formato_na_ui) = INVISIVEL` ou `(aresta.mensagem_formato_na_ui) = INVISIVEL`, e os campos pertencentes à funcionalidade experimental desativada (`mapa_navegacao` quando `navegacao=False`), mantendo visíveis `idioma_original` e os identificadores `uid`, `alvo_uid` e `pontos_uids`.

#### Scenario: Omissão de ext_metadados_arquivo e campos INVISIVEL em aresta_obter_arvore preservando UIDs
- **WHEN** o cliente MCP chama `aresta_obter_arvore` em um croqui contendo extensões `[aresta.ArquivoSetor.ext_metadados_arquivo]`, campos `precomputados`, `malha_estrada`, `arquivos_externos`, `ultima_migracao`, `curadoria_betas`, `compilado` e campos legados de referência (`id`, `ids`, `escalada`, `setor`, `grupo`)
- **THEN** o dicionário retornado em `dados` e `tamanhos_repeated` omite recursivamente todas essas chaves e extensões, mas preserva integralmente os campos `uid`, `alvo_uid` e `pontos_uids` em todas as mensagens

#### Scenario: Omissão de campos e tipos INVISIVEL em aresta_obter_esquema_proto preservando UIDs
- **WHEN** o cliente MCP chama `aresta_obter_esquema_proto` (com ou sem `tipo_mensagem`)
- **THEN** a definição estruturada das mensagens omite os campos internos/depreciados marcados como `INVISIVEL` (como `precomputados`, `malha_estrada`, `compilado` e campos legados de `Referencia`), mantendo documentados os campos `uid`, `alvo_uid` e `pontos_uids`

#### Scenario: Omissão de campos e mensagens experimentais desabilitados no MCP
- **WHEN** o servidor MCP opera com `navegacao=False` e o cliente chama `aresta_obter_arvore` ou `aresta_obter_esquema_proto`
- **THEN** `mapa_navegacao` MUST ser omitido de `Croqui` na árvore, no esquema estruturado e na lista de mensagens disponíveis (excluindo tipos exclusivos de navegação), enquanto `idioma_original` MUST permanecer visível por padrão

### Requirement: Listagem Tabular de Escaladas Cruzadas com Referências de Mapas
O servidor MCP MUST disponibilizar a ferramenta `aresta_listar_escaladas` (aceitando `alvo_setor` e `filtro_nome` opcionais) que percorre setores, grupos e mapas do croqui (incluindo `mapas_gerais`) e retorna uma lista compacta das escaladas enriquecida com `uid`, `indice_no_setor`, `setor_uid`, `setor_nome`, `rotulos_mapa`, `pontos_uids`, `tipo`, `nome`, `dificuldade`, `data_abertura` e `conquistadores`.

#### Scenario: Listagem de todas as escaladas do croqui com rótulos de mapa resolvidos
- **WHEN** o cliente MCP chama `aresta_listar_escaladas` sem filtros (ou filtrando por `alvo_setor` / `filtro_nome`)
- **THEN** o servidor cruza os `alvo_uid` das `referencias` de todos os mapas dos setores e de `mapas_gerais` com os `pontos_de_interesse` correspondentes e retorna a lista de escaladas contendo seus respectivos `rotulos_mapa` e `pontos_uids`

### Requirement: Inserção em Lote e Retorno Explícito de UIDs Gerados em Coleções Repeated
A ferramenta `aresta_adicionar_repeated` MUST aceitar tanto `valor` (item único) quanto `valores` (lista de itens inseridos atomicamente em um único `CmdMacro`) e MUST retornar explicitamente os campos `uid`, `uid_gerado` (quando 1 item for inserido) e `uids_gerados` (lista com os UIDs gerados na ordem de inserção), além do índice inicial inserido e do tamanho final da coleção.

#### Scenario: Adição de item único ou múltiplos itens em lista repeated com retorno de UIDs gerados
- **WHEN** o cliente MCP chama `aresta_adicionar_repeated` passando `valor` (1 item) ou `valores` (lista de N itens) para uma coleção de mensagens com `uid` (como `escaladas` ou `pontos_de_interesse`)
- **THEN** todos os itens recebem `uid` NanoID válido, são inseridos atomicamente no `CroquiModel` (em um único passo de `undo()` quando em lote), o `IndiceUidsModel` é atualizado e o retorno JSON inclui `uids_gerados` (e `uid_gerado` quando unitário)

### Requirement: Remoção Seletiva ou Integral de Referências de Mapa via MCP
O servidor MCP MUST disponibilizar a ferramenta `aresta_remover_referencia_mapa` (apoiada por `MapasController.remover_referencia`) para desvincular pontos específicos (`pontos_uids`) de uma `Referencia` de `alvo_uid` em um `Mapa` ou remover a entrada `Referencia` inteira quando `pontos_uids` for omitido ou quando todos os seus pontos forem removidos.

#### Scenario: Desvinculação seletiva de pontos ou remoção integral de referência em um mapa
- **WHEN** o cliente MCP chama `aresta_remover_referencia_mapa` informando `alvo_mapa`, `alvo_uid` e opcionalmente `pontos_uids`
- **THEN** se `pontos_uids` contiver apenas parte dos pontos vinculados ao `alvo_uid`, o sistema atualiza a `Referencia` mantendo os pontos restantes via `CmdAlterarCampo`; se `pontos_uids` for omitido ou esvaziar todos os pontos da `Referencia`, o sistema remove a entrada `Referencia` via `CmdRemoverRepeated`

### Requirement: Preservação Opt-In de Campos Compatíveis na Troca de Variante Oneof via MCP
As ferramentas `aresta_alterar_campo` e `aresta_alterar_em_lote` MUST aceitar o parâmetro booleano opcional `preservar_campos_compativeis` (padrão `False`). Quando `preservar_campos_compativeis=True` e a mutação alterar a variante ativa de um `oneof` de submensagem, o sistema MUST copiar os campos homônimos compatíveis já preenchidos da variante anterior antes de aplicar os novos valores fornecidos.

#### Scenario: Conversão de modalidade de escalada com preservar_campos_compativeis ativado
- **WHEN** uma `Escalada` do tipo `via_esportiva` (com `nome`, `dificuldade`, `conquistadores`, `data_abertura` e `descricao` preenchidos) é alterada para `via_movel` via `aresta_alterar_campo` ou `aresta_alterar_em_lote` com `preservar_campos_compativeis=True`
- **THEN** a nova submensagem `via_movel` herda automaticamente todos os campos homônimos compatíveis da `via_esportiva` anterior, sobrescrevendo apenas os campos explicitamente informados na chamada, e um único `undo()` restaura a `via_esportiva` original

#### Scenario: Conversão de modalidade de escalada com preservar_campos_compativeis padrão (False)
- **WHEN** o cliente altera a variante de um `oneof` sem informar `preservar_campos_compativeis` (ou com `preservar_campos_compativeis=False`)
- **THEN** a nova submensagem da variante contém apenas os campos explicitamente enviados na chamada, mantendo o comportamento padrão do Protobuf

### Requirement: Coleta Assíncrona de Betas em Background via MCP com Persistência Incremental por Micro-Lote
O servidor MCP MUST disponibilizar `aresta_coletar_betas` (`"iniciar"`, `"status"`, `"cancelar"`) despachando buscas em pools concorrentes por provedor e roteamento multi-via fora da UI thread, gravando micro-lotes em `betas_nao_scorados` via `CroquiController` sem salvar auto-filtrados em `betas_rejeitados`, pulando com `apenas_sem_coleta=True` apenas vias com betas ou pendentes, ignorando placeholders e reportando falhas em até `aguardar_segundos` (`<= 20.0s`).

#### Scenario: Coleta completa rápida dentro da janela de long-polling
- **WHEN** o cliente MCP chama `aresta_coletar_betas(acao="iniciar", aguardar_segundos=15)` para um conjunto de escaladas cuja busca termina antes do tempo limite de espera
- **THEN** o servidor despacha concorrentemente em pools separados por provedor as queries desacopladas (`<via> <pico>` e `<via> <cidade>`) fora da thread principal do Qt, roteia as URLs válidas contra todas as escaladas não-placeholder do croqui, grava os novos candidatos em `betas_nao_scorados` das escaladas correspondentes via `CroquiController` sem poluir `betas_rejeitados` e retorna imediatamente na mesma chamada `status: "concluido"` com os contadores `total_escaladas`, `escaladas_processadas`, `escaladas_restantes`, `novos_candidatos_adicionados`, `total_escaladas_com_nao_scorados` e `total_candidatos_nao_scorados`

#### Scenario: Coleta de grande porte (1.000+ vias) com retorno parcial e persistência incremental por micro-lote
- **WHEN** o cliente MCP inicia uma coleta para um croqui com centenas ou milhares de escaladas que excede `aguardar_segundos` e depois consulta `aresta_coletar_betas(acao="status")` ou solicita `aresta_coletar_betas(acao="cancelar")`
- **THEN** a chamada retorna `status: "em_andamento"` dentro do limite de `aguardar_segundos` sem bloquear a UI nem estourar o timeout da ponte MCP, cada micro-lote de escaladas cujas queries concluíram nos pools é gravado incrementalmente em `curadoria_betas.conteudo` via `CroquiController`, e caso a coleta seja cancelada, as queries pendentes em todos os pools são canceladas e todo o progresso dos micro-lotes já processados permanece preservado no modelo

#### Scenario: Filtragem automática de escaladas já coletadas com apenas_sem_coleta ativado
- **WHEN** o cliente MCP chama `aresta_coletar_betas(acao="iniciar", apenas_sem_coleta=True)` em um croqui onde parte das escaladas já possui betas publicados em `Escalada.betas` ou candidatos pendentes em `betas_nao_scorados` / `betas_nao_revisados`, enquanto outras escaladas não possuem candidatos (ou possuem apenas rejeições humanas em `betas_rejeitados`)
- **THEN** o sistema executa buscas web exclusivamente para as escaladas que ainda não possuem betas aprovados nem candidatos pendentes (e não têm nome placeholder), preservando `betas_rejeitados` como blocklist contra re-importação de mídias já rejeitadas manualmente

### Requirement: Pontuação Atômica e Enxuta de Betas via MCP (aresta_pontuar_betas)
O servidor MCP MUST disponibilizar `aresta_pontuar_betas`, delegando a `CroquiController.pontuar_betas_em_lote` para pontuar `betas_nao_scorados` em um `CmdMacro` aplicando triagem automática nos limiares canônicos (`>= 80` aprova, `30..79` revisão humana, `< 30` rejeita) e explicitando as três faixas na descrição da ferramenta.

#### Scenario: Pontuação em lote de múltiplas escaladas preservando snippets e ordenação decrescente
- **WHEN** o cliente MCP chama `aresta_pontuar_betas` informando candidatos com scores `>= 80`, entre `30` e `79`, e `< 30` junto com `llm_reasoning`
- **THEN** o servidor valida todos os UIDs, URLs e scores antecipadamente, promove candidatos `>= 80` diretamente para `Escalada.betas` (deduplicando por URL normalizada), move candidatos `30..79` para `betas_nao_revisados` em ordem decrescente de score preservando `midia`, `snippets`, `match_multiplas_fontes` e `match_nome_no_snippet` da RAM, move candidatos `< 30` para `betas_rejeitados`, remove os itens avaliados de `betas_nao_scorados` em um único `CmdMacro` reversível por `undo()` e retorna os contadores atualizados incluindo `aprovados_automaticamente`, `enviados_revisao_humana` e `rejeitados_automaticamente`

#### Scenario: Rejeição fail-fast ao receber UID, URL, score ou justificativa inválidos
- **WHEN** `aresta_pontuar_betas` recebe `escalada_uid` inexistente, `url` ausente de `betas_nao_scorados`, `llm_confidence_score` fora de `0..100` (ou booleano) ou `llm_reasoning` vazio em qualquer item
- **THEN** a chamada lança erro antes de empilhar qualquer comando no histórico e o `CroquiModel` permanece inalterado

### Requirement: Listagem Paginada e Enriquecida de Betas Não Scorados via MCP
O servidor MCP MUST disponibilizar a ferramenta `aresta_listar_betas_nao_scorados` (aceitando `offset`, `limite` e `alvo_setor` opcionais) que retorna apenas as escaladas que possuem itens pendentes em `betas_nao_scorados`, enriquecidas com os metadados da escalada (`indice_curadoria`, `escalada_uid`, `nome`, `dificuldade`, `modalidade`, `setor_uid`, `setor_nome`, `pico_nome`, `conquistadores`, `betas_nao_scorados`, `betas_nao_revisados`) e omitindo a lista `betas_rejeitados`.

#### Scenario: Paginação de escaladas com betas_nao_scorados em croqui de grande porte
- **WHEN** o cliente MCP chama `aresta_listar_betas_nao_scorados(offset=0, limite=20)` em um croqui contendo centenas de escaladas e milhares de itens em `betas_rejeitados`
- **THEN** o servidor retorna `total_escaladas_pendentes`, `total_candidatos_pendentes`, `offset`, `limite`, `tem_mais` e a fatia de até 20 itens contendo os metadados de cada escalada e sua lista `betas_nao_scorados`, sem incluir `betas_rejeitados` no payload JSON


### Requirement: Registro Canônico Unificado de Ferramentas MCP Compartilhado com Modo Headless
O registro do catálogo completo de ferramentas MCP de um croqui MUST residir em uma função canônica única compartilhada entre a `JanelaPrincipal` e o modo *headless* (`SessaoEditorHeadless`), expondo sempre as ferramentas estáveis de tradução (`aresta_listar_traducoes_pendentes`, `aresta_salvar_traducoes_croqui`) e registrando as ferramentas de navegação apenas quando `navegacao=True`, refletindo a mesma regra em `aresta_avaliar_qualidade` e `aresta_capturar_canvas`.

#### Scenario: Paridade de ferramentas de domínio entre modo gráfico e modo headless
- **WHEN** uma sessão MCP é inicializada em modo *headless* sobre um croqui aberto
- **THEN** todas as ferramentas estáveis de mutação (`aresta_alterar_campo`, `aresta_alterar_em_lote`, `aresta_adicionar_repeated`, `aresta_remover_repeated`, `aresta_mover_repeated`, `aresta_migrar_escalada`, `aresta_migrar_setor`, referências, imagens e traduções `aresta_listar_traducoes_pendentes`/`aresta_salvar_traducoes_croqui`), inspeção/visão de mapas (`aresta_obter_arvore`, `aresta_listar_escaladas`, `aresta_renderizar_mapa`), conhecimento (`aresta_obter_esquema_proto`, `aresta_listar_skills`, `aresta_ler_skill`, `aresta_avaliar_qualidade`) e ciclo de vida (`aresta_compilar`, `aresta_salvar`, `aresta_status_workspace`) ficam disponíveis e executam diretamente em memória na mesma thread

#### Scenario: Ocultação das ferramentas MCP experimentais quando suas flags estão desligadas
- **WHEN** o catálogo MCP é registrado na `JanelaPrincipal` ou em `SessaoEditorHeadless` com `navegacao=False`
- **THEN** `tools/list` NÃO MUST expor ferramentas de navegação (`aresta_importar_gpx_navegacao`, `aresta_sincronizar_base_navegacao`, `aresta_validar_navegacao_croqui`, `aresta_renderizar_mapa_navegacao` e edição de grafo), mas MUST expor `aresta_listar_traducoes_pendentes` e `aresta_salvar_traducoes_croqui` por padrão
- **AND** `aresta_avaliar_qualidade` MUST omitir apenas as tarefas de navegação de seu resumo, etapas e `tarefas_pendentes`, mantendo `etapa2_traducoes_croqui` sempre ativa
- **AND** ao habilitar `--habilitar-navegacao`, as ferramentas e critérios de navegação voltam a ser expostos integralmente

#### Scenario: Retorno descritivo ao capturar viewport de janela em modo headless
- **WHEN** um cliente invoca `aresta_capturar_canvas` em uma sessão *headless* onde não há widgets de interface gráfica instanciados
- **THEN** o servidor MCP retorna `isError: True` com mensagem clara informando que o viewport gráfico não está disponível em modo *headless* e orientando o uso de `aresta_renderizar_mapa` ou `aresta_obter_arvore`

### Requirement: Adição e Remoção de Betas por URL na Curadoria via MCP
O servidor MCP MUST disponibilizar `aresta_adicionar_betas_revisao` e `aresta_remover_betas`, operando por `(escalada_uid, url)` com normalização/identidade canônica de URL e reversibilidade atômica via `QUndoStack`.

#### Scenario: Adição de beta para revisão sem nota e com nota (incluindo resgate de rejeitados)
- **WHEN** o cliente MCP chama `aresta_adicionar_betas_revisao` com itens contendo `escalada_uid`, `url` e opcionalmente `titulo`, `fonte`, `snippets`, `llm_confidence_score` e `llm_reasoning`
- **THEN** o sistema valida todos os itens previamente (*fail-fast*), normaliza a URL, infere `FonteMidia` quando omitida, resgata o item caso esteja em `betas_rejeitados`, mantém intacto se já aprovado em `Escalada.betas`, e insere/atualiza o item em `betas_nao_revisados` (ordenado por score decrescente quando informado score + justificativa) ou em `betas_nao_scorados` (quando sem nota) em um único `CmdMacro`

#### Scenario: Rejeição fail-fast ao informar parâmetros inválidos em aresta_adicionar_betas_revisao
- **WHEN** um item em `aresta_adicionar_betas_revisao` informa `escalada_uid` inexistente, URL inválida/não classificável, `fonte` inválida, apenas um entre `llm_confidence_score` e `llm_reasoning`, ou score fora de `0..100`
- **THEN** a chamada falha antes de empilhar qualquer comando no histórico e o `CroquiModel` permanece inalterado

#### Scenario: Remoção de beta por URL com bloqueio contra re-scraping ou exclusão definitiva
- **WHEN** o cliente MCP chama `aresta_remover_betas` informando `escalada_uid` e `url` (com `bloquear_futura_coleta=True` padrão ou `False`)
- **THEN** o sistema remove a mídia correspondente de `Escalada.betas`, `betas_nao_revisados` ou `betas_nao_scorados`, movendo-a para `betas_rejeitados` quando `bloquear_futura_coleta=True` ou excluindo-a também de `betas_rejeitados` quando `bloquear_futura_coleta=False`, em um único `CmdMacro` reversível por `undo()`/`redo()`

#### Scenario: Rejeição fail-fast ao tentar remover URL ausente em aresta_remover_betas
- **WHEN** `aresta_remover_betas` recebe `escalada_uid` inexistente ou `url` não encontrada nas listas aplicáveis da escalada
- **THEN** a chamada falha antes de alterar qualquer estado no `CroquiModel` e retorna `isError: True`

### Requirement: Failover Automático da Porta Primária e Saneamento de Sessões MCP Órfãs
Quando a janela detentora da porta MCP primária (`27378` ou `ARESTA_MCP_PORTA`) for encerrada limpa ou abruptamente, uma janela sobrevivente em porta secundária MUST adquirir automaticamente a porta primária em segundo plano, promovendo sua sessão em `mcp_sessao.json` e `mcp_sessoes.json` sem interromper sua porta secundária nem exigir reconfiguração do cliente. Sessões cujas portas locais não estejam mais ativas MUST ser podadas no roteamento, na listagem e na ponte `stdio`.

#### Scenario: Reaquisição automática da porta 27378 após fechamento ou morte abrupta da primeira janela
- **WHEN** a Janela #1 (na porta primária `27378` com o croqui `"A"`) é fechada ou encerrada abruptamente (`kill`) enquanto a Janela #2 (iniciada em porta secundária `27379+` com o croqui `"B"`) permanece aberta
- **THEN** a Janela #2 adquire automaticamente o listener HTTP/SSE na porta `27378` (mantendo também sua porta secundária ativa), remove o registro órfão de `"A"`, atualiza `mcp_sessao.json` e `mcp_sessoes.json` para apontar para `"B"` na porta `27378`, e responde às chamadas MCP enviadas a `127.0.0.1:27378` sem exigir `id_croqui` quando restar apenas `"B"` aberto

#### Scenario: Eleição entre múltiplas janelas sobreviventes e manutenção do proxy
- **WHEN** três janelas estão abertas (`"A"` em `27378`, `"B"` em `27379` e `"C"` em `27380`) e a Janela #1 (`"A"`) é encerrada
- **THEN** exatamente uma das janelas sobreviventes assume a porta `27378`, atualiza o registro de sessões ativas apenas com `"B"` e `"C"`, e passa a encaminhar via proxy local as chamadas na porta `27378` destinadas ao `id_croqui` da outra janela sobrevivente

#### Scenario: Poda automática de sessão secundária encerrada abruptamente
- **WHEN** uma janela secundária (`"B"` na porta `27379`) é encerrada abruptamente sem desregistrar sua sessão enquanto a Janela #1 (`"A"` na porta `27378`) continua aberta
- **THEN** o servidor MCP e a listagem `aresta_listar_croquis` descartam a sessão inativa da porta `27379`, removem-na de `mcp_sessoes.json` e voltam a operar sobre `"A"` sem exigir desambiguação por `id_croqui`

#### Scenario: Failover automático da ponte stdio quando mcp_sessao.json aponta para porta inativa
- **WHEN** um cliente conectado via ponte `stdio` envia uma requisição JSON-RPC enquanto `mcp_sessao.json` ainda referencia uma porta recém-encerrada, mas existe outra sessão ativa em `mcp_sessoes.json`
- **THEN** a ponte `stdio` descobre a sessão sobrevivente ativa, promove-a em `mcp_sessao.json`, poda a entrada morta e entrega a resposta JSON-RPC sem erro de conexão

#### Scenario: Fechamento da primeira janela quando múltiplas janelas coexistem no mesmo processo
- **WHEN** duas janelas estão abertas dentro do mesmo processo do aplicativo e o usuário fecha a primeira janela mantendo a segunda aberta
- **THEN** o aplicativo promove a janela sobrevivente sem encerrar o loop de eventos e mantém o servidor MCP respondendo normalmente na porta primária para o croqui da segunda janela

### Requirement: Ferramentas MCP de Importação, Sincronização e Edição de Navegação
O servidor MCP MUST disponibilizar ferramentas thread-safe integradas ao `QUndoStack` para importar arquivos `.gpx` (`aresta_importar_gpx_navegacao`), sincronizar OSM e relevo Terrarium `z=14` (`aresta_sincronizar_base_navegacao`), dividir/juntar trechos (`aresta_dividir_trecho_navegacao`, `aresta_juntar_trechos_navegacao`) e resolver conflitos (`aresta_resolver_conflito_waypoint`).

#### Scenario: Importação de lote GPX e resolução de conflito via MCP
- **WHEN** um agente invoca `aresta_importar_gpx_navegacao` para um pico e em seguida chama `aresta_resolver_conflito_waypoint` em um ponto sinalizado
- **THEN** o servidor deduplica os trechos e consolida o ponto único no modelo via comandos reversíveis na `QUndoStack`

### Requirement: Ferramentas MCP de Validação e Renderização Visual de Navegação
O servidor MCP MUST expor `aresta_validar_navegacao_pico` (retornando diagnóstico de conectividade, conflitos pendentes e setores desvinculados) e `aresta_renderizar_mapa_navegacao` (retornando metadados JSON e imagem PNG Base64 do mapa geográfico renderizado com grade graduada).

#### Scenario: Renderização visual e diagnóstico topológico via MCP
- **WHEN** o cliente MCP chama `aresta_validar_navegacao_pico` e `aresta_renderizar_mapa_navegacao` para um pico
- **THEN** o servidor retorna o relatório estruturado de saúde topológica e os blocos intercalados `[Texto JSON, Imagem PNG Base64]` com curvas de nível, trilhas, destinos e grade geográfica

### Requirement: Criação e Atualização de Pull Request via MCP Acoplada à Interface Gráfica
O servidor MCP MUST expor `aresta_criar_pull_request` (`requer_croqui=True`, `executar_na_thread_qt=False`) operando apenas em `ExperimentalWorkspace`, com progresso visível na GUI, diálogo de sucesso não-modal e timeout estendido no proxy multi-janela.

#### Scenario: Criação de nova Pull Request via MCP com feedback visual não-modal na GUI
- **WHEN** o cliente MCP chama `aresta_criar_pull_request` em um croqui aberto em `ExperimentalWorkspace` com sessão autenticada válida, `titulo` e `descricao`
- **THEN** o sistema salva alterações pendentes (quando `salvar_antes=True`), valida compilação limpa, executa `TarefaPublicacao` exibindo o progresso na janela do Editor sem congelar a UI, atualiza `croqui_experimental.yaml`, exibe `DialogoSucessoPR` em modo não-modal (`show()`) e retorna imediatamente `{status, modo, pr_number, pr_url, nome_branch, arquivos_modificados}`

#### Scenario: Escape gate para erros de compilação em aresta_criar_pull_request
- **WHEN** o croqui possui erros de compilação e o cliente MCP chama `aresta_criar_pull_request` com `permitir_com_erros_compilacao=False` (padrão)
- **THEN** o servidor MCP recusa o envio retornando `isError: True` com a lista de erros de compilação e orientação para confirmar explicitamente com `permitir_com_erros_compilacao=True` caso deseje enviar para revisão remota
- **AND** quando chamado novamente com `permitir_com_erros_compilacao=True`, a publicação prossegue normalmente

#### Scenario: Pré-visualização segura com dry_run ativado
- **WHEN** o cliente MCP chama `aresta_criar_pull_request(dry_run=True)`
- **THEN** o sistema executa as validações de workspace, loja, sessão, compilação e diff de arquivos, retornando `{status: "previa", modo_previsto, arquivos_modificados, pr_existente_url}` sem executar commit, push ou criação de PR

#### Scenario: Rejeição fail-fast em modos sem suporte ou sem sessão autenticada
- **WHEN** `aresta_criar_pull_request` é invocada em `LocalRepoWorkspace`, `HeadlessWorkspace`, sem sessão autenticada válida ou com atualização pendente na loja
- **THEN** o servidor MCP retorna `isError: True` com mensagem descritiva antes de iniciar qualquer operação Git ou HTTP

#### Scenario: Retorno estruturado em caso de conflito remoto na branch da PR existente
- **WHEN** o croqui possui uma PR aberta cuja branch remota diverge com conflito de merge das alterações locais durante `aresta_criar_pull_request`
- **THEN** o sistema interrompe o push sem abrir diálogo modal bloqueante e retorna `{status: "conflito", nome_branch, arquivos_conflito, mensagem}`

### Requirement: Diagnóstico Enriquecido de Qualidade para Hillclimb e Roteamento Multi-Janela
A ferramenta `aresta_avaliar_qualidade` MUST operar com `requer_croqui=True` (com roteamento proxy multi-janela) e retornar regras, metas, autonomia de IA, lista completa de ferramentas MCP e skills, `detalhes` por sub-critério e `pendencias` paginadas por `UID`.

#### Scenario: Roteamento multi-janela e avaliação do croqui em memória por aresta_avaliar_qualidade
- **WHEN** dois croquis distintos estão abertos em janelas separadas e o cliente MCP chama `aresta_avaliar_qualidade(id_croqui="<croqui_secundario>")` na porta primária
- **THEN** o servidor encaminha a chamada via proxy para a janela dona de `<croqui_secundario>` e avalia o estado atual em memória daquele croqui (e quando chamado sem croqui aberto, retorna erro da guarda defensiva)

#### Scenario: Diagnóstico completo por UID, regras, ferramentas MCP e autonomia para hillclimb
- **WHEN** o cliente MCP chama `aresta_avaliar_qualidade` (com ou sem `id_tarefa`, `offset_pendencias` e `limite_pendencias`)
- **THEN** cada tarefa retornada inclui `tipo_pontuacao`, `meta_proporcao`, `minimo_para_concluir`, `faltam_para_concluir`, `ganho_por_item_aprox`, `regra_pontuacao`, `autonomia_ia`, `ferramentas_mcp`, `skills_recomendadas`, `orientacao_handoff_humano`, `detalhes` específicos dos sub-critérios e a fatia paginada de `pendencias` com `uid`, `nome`, `campos_faltantes`, `alvo_mcp`, `total_pendencias` e `tem_mais_pendencias`

### Requirement: Criação Ergonômica de Páginas do Croqui via MCP (aresta_criar_pagina_croqui)
O servidor MCP MUST disponibilizar `aresta_criar_pagina_croqui` (`requer_croqui=True`) para criar subpáginas ou definir o conteúdo base em `Croqui.paginas` (`secao ∈ {"regras", "explorar", "comunidade"}`, `destino ∈ {"subpagina", "conteudo_base"}`, padrão `"subpagina"`), sanitizando o nome `.md`, rejeitando `uid` do chamador, gerando NanoID via `gerar_uid()`, empilhando no `QUndoStack` e retornando `uid`, `caminho` e `arquivo`.

#### Scenario: Criação de página em seção estruturada com NanoID gerado pelo servidor
- **WHEN** o cliente MCP chama `aresta_criar_pagina_croqui(secao="regras", titulo="Código de Conduta", conteudo_markdown="# Conduta\nRespeite o local.", subtitulo="Boas práticas")`
- **THEN** o servidor gera um `uid` NanoID 14c via CSPRNG, cria a `PaginaTexto` em `Croqui.paginas.regras.subpaginas` com `ArquivoMarkdown` hidratado e `caminho_novo="codigo_de_conduta.md"`, empilha o comando no `QUndoStack`, reindexa `IndiceUidsModel` e retorna `{status: "ok", secao: "regras", destino: "subpagina", uid: "<nanoid>", caminho: "paginas.regras.subpaginas.<idx>", arquivo: "codigo_de_conduta.md"}`

#### Scenario: Definição da capa inline de Explorar via aresta_criar_pagina_croqui
- **WHEN** o cliente MCP chama `aresta_criar_pagina_croqui(secao="explorar", destino="conteudo_base", conteudo_markdown="![Capa](imagens/capa.webp)\nBem-vindo!")` (ou `destino="conteudo_base"` em `"regras"` ou `"comunidade"`)
- **THEN** o servidor define `Croqui.paginas.<secao>.conteudo` via `QUndoStack` com `caminho_novo="<secao>.md"` (ou `nome_arquivo` sanitizado se informado) e retorna `{status: "ok", secao: "<secao>", destino: "conteudo_base", uid: "", caminho: "paginas.<secao>.conteudo", arquivo: "<secao>.md"}`

#### Scenario: Rejeição fail-fast ao informar seção inválida ou título ausente
- **WHEN** o cliente MCP chama `aresta_criar_pagina_croqui` com `secao` fora de `{"regras", "explorar", "comunidade"}` (incluindo `"capa"` legado), com `destino` fora de `{"subpagina", "conteudo_base"}`, ou sem `titulo` preenchido quando `destino == "subpagina"`
- **THEN** o servidor lança erro antes de empilhar qualquer comando na `QUndoStack` e retorna `isError: True` com mensagem descritiva

### Requirement: Proibição Fail-Fast de UID Enviado pelo Agente na Criação de Entidades via MCP
Em qualquer ferramenta MCP que crie novas entidades Protobuf dotadas de `uid` (`aresta_adicionar_repeated` e `aresta_criar_pagina_croqui`), o servidor MUST rejeitar *fail-fast* qualquer payload de criação que informe o campo `uid` (inclusive em submensagens aninhadas), gerando todos os `uid`s exclusivamente via `gerar_uid()` e retornando os `uid`s gerados e o caminho na árvore.

#### Scenario: Rejeição fail-fast ao enviar uid em aresta_adicionar_repeated
- **WHEN** o cliente MCP chama `aresta_adicionar_repeated` tentando inserir um item (ou lista em `valores`) que contenha `"uid"` preenchido no objeto de entrada ou em um sub-item aninhado (como `PaginaTexto`, `Setor`, `Escalada` ou `PontoDeInteresse`)
- **THEN** o servidor rejeita a chamada com `ValueError` antes de mutar o `CroquiModel` ou empilhar qualquer comando na `QUndoStack`, informando que `uid`s são gerados exclusivamente pelo servidor

#### Scenario: Criação limpa sem uid retorna uid gerado e caminho na árvore
- **WHEN** o cliente MCP chama `aresta_adicionar_repeated` omitindo `uid` para criar uma `PaginaTexto`, `Escalada`, `Setor` ou `PontoDeInteresse`
- **THEN** o servidor gera um NanoID 14c válido via `gerar_uid()`, empilha o comando no `QUndoStack`, atualiza `IndiceUidsModel` e retorna `uid`, `uid_gerado`, `uids_gerados` e `caminho` na árvore

### Requirement: Modo Ponte stdio Embutido no Executável (`--mcp-bridge`)
O ponto de entrada principal do Editor (`editor/main.py`) MUST tratar a flag `--mcp-bridge` antes de qualquer importação de `PySide6` ou configuração de ambiente gráfico, reconfigurando `stdin`, `stdout` e `stderr` em UTF-8 e executando `executar_ponte_stdio` com timeout compatível com ferramentas longas (`>= 180 s`) e respeito a `ARESTA_MCP_PORTA`.

#### Scenario: Execução do executável com --mcp-bridge sem inicializar GUI
- **WHEN** o Editor é invocado com o argumento `--mcp-bridge` recebendo JSON-RPC 2.0 com caracteres acentuados UTF-8 em `stdin`
- **THEN** o processo encaminha mensagens linha a linha entre `stdin`/`stdout` e a instância do `ServidorMCP` alvo (respeitando `ARESTA_MCP_PORTA` em multi-janela) sem importar `PySide6.QtWidgets` e encerra com código `0` ao final da entrada

### Requirement: Empacotamento e Resolução Congelada das Skills de Domínio de Croqui
Os pipelines de empacotamento do Editor (Windows, macOS, tarball de código-fonte e Linux Flatpak) MUST empacotar estritamente as 7 skills de domínio de croqui e `aresta_api/proto/croqui.proto` (excluindo arquivos `*_test.py` e `*_fake.py` em produção), e o servidor MCP MUST resolver ambos os caminhos em desenvolvimento, PyInstaller (`sys._MEIPASS`) e Flatpak.

#### Scenario: Leitura de skills e esquema Protobuf via MCP em build empacotado
- **WHEN** `aresta_listar_skills`, `aresta_ler_skill` e `aresta_obter_esquema_proto` são chamados em ambiente empacotado sob `sys._MEIPASS` ou `/app/share/aresta-editor`
- **THEN** as ferramentas localizam as 7 skills de domínio de croqui e `croqui.proto` sem depender de clone do repositório Git e sem incluir bibliotecas `*_fake.py` no pacote final

### Requirement: Smoke Tests Reais de Integração MCP e ACP na Tela de Abertura e com Croqui Aberto
O repositório MUST manter smoke tests determinísticos e 100% offline cobrindo MCP (HTTP e `--mcp-bridge` stdio) e ACP real (subprocesso Python mínimo via `fabrica_conexao_acp_sdk` de produção) na `TelaDeCarregamento` e na `JanelaPrincipal`, tanto na suíte `pytest` quanto em `smoke_test_pacote.py`.

#### Scenario: Smoke test de subprocesso ACP real e ponte MCP stdio na Tela de Abertura até Croqui Aberto
- **WHEN** a suíte de smoke/integração executa o fluxo ponta a ponta com um agente ACP mínimo real em Python via `stdio` e a ponte `--mcp-bridge`
- **THEN** o cliente ACP conecta via `fabrica_conexao_acp_sdk` real sem `TypeError`, executa ferramentas MCP na `TelaDeCarregamento`, realiza handoff contínuo da sessão ao abrir/importar o croqui na `JanelaPrincipal`, executa leitura/edição MCP no croqui aberto com Undo por turno, bloqueia ferramentas proibidas (`run_command`) na jaula fail-closed e encerra com código 0

#### Scenario: Smoke test pós-build do pacote empacotado cobrindo MCP stdio e modo --habilitar-acp
- **WHEN** `smoke_test_pacote.py` valida o binário empacotado (Windows, macOS ou Linux Flatpak)
- **THEN** a passagem padrão (sem `--habilitar-acp`) valida MCP HTTP e a ponte `--mcp-bridge` do executável empacotado tanto na `TelaDeCarregamento` quanto na `JanelaPrincipal`, e a verificação com `--habilitar-acp` valida a conexão ACP real do binário empacotado contra o agente ACP mínimo via `--acp-smoke-agent` atravessando a abertura de croqui com handoff até a `JanelaPrincipal`
