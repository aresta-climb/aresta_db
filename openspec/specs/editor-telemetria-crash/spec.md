# editor-telemetria-crash Specification

## Purpose
Prover telemetria silenciosa de falhas e diagnósticos de sessão para o Editor Aresta via Sentry, incluindo sanitização de dados pessoais e caminhos locais, registro cronológico de breadcrumbs de comandos e logs, anexação do diário transacional e integração contínua com campanhas do Robô Caótico.

## Requirements

### Requirement: Inicialização da Telemetria e Captura Global de Erros
O Editor Aresta SHALL inicializar o cliente Sentry em `editor/core/telemetria.py` com `auto_enabling_integrations=False`, capturar exceções não tratadas (`sys.excepthook` e `threading.excepthook`), registrar processador global para anexar `diario_pendente.bin` e `diario_salvo.bin` em todo evento `error`/`fatal` (inclusive via `LoggingIntegration`) e sanitizar caminhos locais e tokens em `before_send` e `before_send_metric`.

#### Scenario: Exceção não tratada na interface gráfica
- **WHEN** uma exceção não tratada é disparada em um callback ou slot do PySide6
- **THEN** o interceptador global captura a exceção, anexa os arquivos de diário disponíveis e submete o evento de erro ao Sentry com `sentry_sdk.flush()`.

#### Scenario: Exceção em thread de sincronização em segundo plano
- **WHEN** uma thread de background (worker) sofre uma falha fatal não capturada
- **THEN** o `threading.excepthook` intercepta o erro e submete o relatório de diagnóstico ao Sentry com `sentry_sdk.flush()`.

#### Scenario: Inicialização rápida sem auto-integrações externas
- **WHEN** a função de inicialização da telemetria for executada no arranque da aplicação
- **THEN** o cliente Sentry SHALL ser inicializado com `auto_enabling_integrations=False`
- **THEN** o tempo gasto na inicialização do Sentry não SHALL bloquear a inicialização ou renderização da interface gráfica.

### Requirement: Sanitização de Dados Sensíveis e Nomes de Usuário (PII)
O sistema SHALL sanitizar todos os eventos e breadcrumbs antes do envio ao Sentry através do interceptador `before_send`, substituindo caminhos absolutos do sistema operacional contendo nomes de usuários por `%APPDATA%`, `%LOCALAPPDATA%` ou `%USERPROFILE%` (suportando tanto barras simples normais/invertidas quanto barras duplas escapadas em strings serializadas), e removendo quaisquer tokens de autenticação ou credenciais sensíveis.

#### Scenario: Sanitização de caminhos no Windows
- **WHEN** uma mensagem de log ou stack trace contém o caminho `C:\Users\joaosilva\AppData\Roaming\editor_aresta\croquis\setor.yaml`
- **THEN** o interceptador `before_send` substitui o trecho pelo caminho sanitizado `%APPDATA%\editor_aresta\croquis\setor.yaml` antes de realizar o envio.

#### Scenario: Sanitização de caminhos com barras duplas escapadas
- **WHEN** uma mensagem de erro contém caminhos serializados via `repr()`, listas, tuplas ou exceções (ex: `C:\\Users\\joaosilva\\AppData\\Local\\Packages\\...`)
- **THEN** o interceptador `before_send` substitui o trecho escapado pelo identificador sanitizado correspondente (`%LOCALAPPDATA%\\Packages\\...`) sem vazar o nome de usuário local.

#### Scenario: Sanitização de tokens de autenticação
- **WHEN** um token do GitHub (`ghp_...` ou `gho_...`) estiver presente no contexto do erro
- **THEN** o token é substituído por `[TOKEN_OCULTADO]` antes do envio.

### Requirement: Geração de Imagem WebP Anonimizada
O sistema SHALL prover a biblioteca utilitária `editor/core/imagem_anonimizada.py` com a função `gerar_webp_anonimizado(img_bytes)` que, para qualquer buffer de imagem válido, gere uma imagem WebP composta por pixels homogêneos mantendo rigorosamente a largura (`width`) e a altura (`height`) originais, atingindo tamanho inferior a 150 bytes.

#### Scenario: Anonimização de imagem para anexo de telemetria
- **WHEN** um comando contendo uma fotografia de alta resolução (ex: 4000x3000 pixels e 8 MB) é preparado para envio de telemetria (`anonimizado=True`)
- **THEN** a imagem é convertida em um WebP anonimizado de 4000x3000 pixels com tamanho inferior a 150 bytes, sem transferir o conteúdo visual original do usuário.

### Requirement: Logging Estruturado Integrado
O módulo `editor/` SHALL utilizar `editor/core/registro_log.py` para saída sanitizada em console integrada ao Sentry. Registros `INFO`/`WARNING` SHALL gerar apenas breadcrumbs sem abrir issue, enquanto `ERROR`/`CRITICAL` SHALL gerar evento no Sentry com anexo automático do diário e paridade com o Robô Caótico. O uso de `print(...)` fora de pontos CLI explícitos SHALL ser proibido.

#### Scenario: Registro de ações do usuário em breadcrumbs
- **WHEN** o editor executa `logger.info("Sincronização iniciada com branch %s", branch)` ou `logger.warning(...)`
- **THEN** a mensagem é emitida de forma sanitizada no console e adicionada como breadcrumb no Sentry sem criar issue de erro.

#### Scenario: Registro de erro via logger anexa diário automaticamente no Sentry
- **WHEN** qualquer módulo do editor registra `logger.error(...)` ou `logger.critical(...)` com o diário transacional ativo
- **THEN** o evento enviado ao Sentry pela `LoggingIntegration` SHALL conter automaticamente os anexos `diario_pendente.bin` e `diario_salvo.bin` (quando existentes e não vazios), sem duplicação de anexos.

### Requirement: Envio de Receita do Robô Caótico no Contexto do Sentry
A biblioteca `editor/core/telemetria.py` SHALL manter o cliente Sentry continuamente ativo durante toda a campanha do Robô Caótico (registrando em tempo real os *breadcrumbs* de comandos do histórico e logs da aplicação) e, ao reportar uma falha inédita encontrada pelo robô, SHALL definir nível de severidade `fatal`, anexar o contexto estruturado `contexts.receita_robo_caotico` e anexar o arquivo `.json` da receita (`content_type="application/json"`) ao escopo do evento enviado ao Sentry.

#### Scenario: Captura de falha inédita encontrada pelo Robô Caótico
- **WHEN** o motor do Robô Caótico executa uma campanha com o envio ao Sentry habilitado e uma semente sofre uma falha inédita
- **THEN** o evento enviado ao Sentry SHALL conter o *stacktrace* real da exceção, todos os *breadcrumbs* cronológicos registrados durante os passos daquela semente até o momento da falha, `level="fatal"`, a tag `origem_crash="robo_caotico"`, o contexto estruturado `contexts.receita_robo_caotico` e o arquivo `.json` completo da receita anexado ao evento.

### Requirement: Diagnóstico e Reprodução de Receitas do Editor via MCP Sentry
A skill `diagnosticar-issue-sentry` SHALL documentar o fluxo de extração de `contexts.receita_robo_caotico` para issues do `aresta_db`, orientando o salvamento da receita em `editor/caos/caminhos_regressao/` e sua execução via `pytest editor/caos/regressao_caminhos_test.py`.

#### Scenario: Reprodução de issue do Editor Aresta gerada pelo Robô Caótico
- **WHEN** um agente investiga uma Issue do GitHub do `aresta_db` vinculada a um evento do Sentry que possui `contexts.receita_robo_caotico`
- **THEN** o agente SHALL salvar o JSON da receita em `editor/caos/caminhos_regressao/issue_<NUMERO>_seed_<SEED>.json` e reproduzir a falha executando `uv run pytest editor/caos/regressao_caminhos_test.py` antes de aplicar a correção.

### Requirement: Classificação Explícita do Ambiente na Inicialização da Telemetria
Ao inicializar o cliente Sentry, o sistema SHALL definir explicitamente o atributo `environment` conforme o contexto de execução ou sobrescrita por variável de ambiente, distinguindo eventos de desenvolvimento local, campanhas do Robô Caótico e builds distribuídos de produção.

#### Scenario: Classificação automática do ambiente entre produção, desenvolvimento e Robô Caótico
- **WHEN** a telemetria é inicializada sem `ARESTA_SENTRY_AMBIENTE` definida
- **THEN** o atributo `environment` do Sentry SHALL ser `robo_caotico` quando houver sessão ativa do Robô Caótico, `production` quando o processo estiver executando como pacote congelado (`sys.frozen`) e `development` quando estiver executando diretamente a partir do código-fonte Python.

#### Scenario: Sobrescrita explícita de ambiente por variável de ambiente
- **WHEN** a variável de ambiente `ARESTA_SENTRY_AMBIENTE` estiver preenchida com um identificador não vazio no momento da inicialização da telemetria
- **THEN** o cliente Sentry SHALL adotar exatamente esse valor como `environment`.

### Requirement: Anexo Automático do Diário, Isolamento de Escopo e Envio Não-Bloqueante
As capturas explícitas (`capturar_excecao`, `capturar_falha_submissao` e `reportar_erro`) SHALL usar escopo isolado (`new_scope()`) e envio assíncrono (`aguardar_envio=False`) para erros recuperáveis na UI, reservando `flush()` síncrono para falhas fatais e encerramento. O funil unificado `reportar_erro` SHALL gerar log local e exatamente um único evento no Sentry (sem duplicar com `LoggingIntegration`).

#### Scenario: Isolamento de escopo entre eventos consecutivos
- **WHEN** um evento fatal com `etapa_falha="boot"` é capturado e posteriormente um erro recuperável com `etapa_falha="editor_imagens"` é reportado na mesma sessão
- **THEN** o segundo evento SHALL carregar exclusivamente suas próprias tags e nível `error`, sem herdar `level="fatal"` nem `etapa_falha="boot"` do evento anterior.

#### Scenario: Envio não-bloqueante para erros recuperáveis na UI
- **WHEN** `reportar_erro` ou `capturar_excecao` é invocado com o padrão `aguardar_envio=False`
- **THEN** o evento é enfileirado no transporte do Sentry sem invocar `sentry_sdk.flush()`, mantendo a thread de interface responsiva.

#### Scenario: Unicidade do evento ao reportar erro pelo funil unificado
- **WHEN** um módulo invoca `reportar_erro(erro, etapa="carregar_imagem")`
- **THEN** a falha é registrada no logger `aresta_editor` em nível `ERROR` (visível no terminal e detectável pelo Robô Caótico) e enviada ao Sentry como exatamente um único evento estruturado com tags, contexto e diário anexado.

### Requirement: Classificação de Falhas Externas via Telemetria de Frequência sem Issue
O sistema SHALL classificar erros via `editor/core/classificador_erros.py` entre `interna_editor` e `externa_ambiental` (rede, DNS, timeout, socket/TLS, HTTP transitório `408/429/502/503/504` e arquivo externo inválido). Falhas externas SHALL ser registradas via `registrar_falha_externa(...)` com breadcrumb `WARNING` e `sentry_sdk.metrics.count("editor.falha_externa", 1, ...)`, sem criar issues no Sentry.

#### Scenario: Falha transitória de rede ou HTTP 503 vira métrica e breadcrumb sem abrir issue
- **WHEN** ocorre uma falha de conexão, timeout ou resposta HTTP `503` em sincronização Git, tiles de satélite, Overpass/Terrarium, Supabase ou servidor celular
- **THEN** o classificador identifica a falha como externa/ambiental, registra log `WARNING` (breadcrumb) e emite um incremento em `editor.falha_externa` via Sentry Metrics, sem gerar evento de erro/issue no Sentry.

#### Scenario: Anomalia interna ou HTTP 500 abre issue de erro no Sentry
- **WHEN** ocorre um erro interno do editor (ex.: `FileNotFoundError` em recurso gerenciado do croqui, `RuntimeError`, erro de serialização ou resposta HTTP `500`)
- **THEN** o sistema reporta o erro como evento `ERROR` no Sentry com stacktrace, contexto sanitizado e diário anexado.

### Requirement: Captura Nativa de Mensagens C++ do Qt
O Editor Aresta SHALL instalar `qInstallMessageHandler` (`editor/core/captura_qt.py`) na inicialização desktop para capturar diagnósticos C++ do Qt com guarda anti-reentrância, roteando `QtCriticalMsg`/`QtFatalMsg` para `logger.error`/`logger.critical` e `QtWarningMsg` para `logger.warning` (apenas breadcrumb).

#### Scenario: Mensagem QtCriticalMsg encaminhada para o Sentry
- **WHEN** a camada C++ do Qt emite uma mensagem `QtCriticalMsg` (ex.: erro de thread affinity ou falha crítica de renderização)
- **THEN** o handler instalado registra `logger.error` com prefixo `[Qt Critical]`, disparando o evento correspondente ao Sentry com diário anexado.

#### Scenario: Mensagem QtWarningMsg registrada apenas como breadcrumb
- **WHEN** a camada C++ do Qt emite uma mensagem `QtWarningMsg`
- **THEN** o handler instalado registra `logger.warning` com prefixo `[Qt Warning]`, adicionando breadcrumb de contexto sem abrir issue de erro no Sentry.

### Requirement: Funil Central de Diálogos de Mensagem e Guardas AST de Observabilidade
Todo diálogo `QMessageBox` em código de produção SHALL passar por `editor/views/dialogos_mensagem.py`, workers e servidor MCP SHALL reportar exceções internas inesperadas, e `editor/arquitetura_mvc_test.py` SHALL impor guardas AST proibindo `QMessageBox` direto fora do funil central, `except` amplo sem observabilidade/propagação e `print(...)` fora de CLIs.

#### Scenario: Erro exibido no Editor de Imagens chega automaticamente ao terminal e ao Sentry
- **WHEN** ocorre uma falha inesperada ao carregar ou transformar uma imagem no `WidgetEditorImagens` e `exibir_erro` é acionado
- **THEN** o editor exibe o alerta ao usuário, grava o erro no terminal e envia exatamente um evento estruturado ao Sentry (com diário anexado e sem bloquear a UI).

#### Scenario: Erro interno inesperado em ferramenta MCP é reportado ao Sentry
- **WHEN** uma ferramenta MCP falha com exceção interna inesperada (ex.: `RuntimeError`, `TypeError`, `AttributeError`)
- **THEN** o servidor MCP reporta o erro ao Sentry e devolve `isError: true` no JSON-RPC; quando a falha for de validação de argumentos (`ValueError`, `KeyError`, `LookupError`), registra apenas `logger.warning` sem abrir issue.

#### Scenario: Guarda AST bloqueia regressão de pontos cegos
- **WHEN** um módulo de produção em `editor/` adiciona `QMessageBox.critical(...)`, `except Exception: pass` sem log ou `print(...)` fora de CLI
- **THEN** a suíte `editor/arquitetura_mvc_test.py` SHALL falhar imediatamente indicando o arquivo, a linha e o mecanismo canônico obrigatório.

### Requirement: Distinção Tipada entre Validação de Conteúdo do Croqui e Erros Internos do Compilador
O sistema SHALL classificar erros de compilação exclusivamente por tipo de exceção (`ErroValidacaoCroqui` e `ErroValidacaoCompilacao`), mantendo apenas erros genuínos de validação de conteúdo/schema do croqui como `WARNING` local sem abrir issue no Sentry. Qualquer outra exceção durante a compilação (bugs internos, vazamentos de *Shadow State* ou ausência de recurso gerenciado) MUST ser reportada ao Sentry via `reportar_erro` e registrada em `ERROR`.

#### Scenario: Erro genuíno de validação de conteúdo do croqui não abre issue no Sentry
- **WHEN** a compilação de um croqui falha exclusivamente por erro genuíno de validação de conteúdo ou schema (ex.: imagem em formato PNG proibido, ponto de interesse fora dos limites ou UID obrigatório inválido)
- **THEN** o compilador propaga `ErroValidacaoCompilacao` com causa `ErroValidacaoCroqui` e o editor exibe o diagnóstico ao usuário registrando apenas `logger.warning`, sem abrir issue no Sentry.

#### Scenario: Bug interno ou vazamento de Shadow State durante a compilação é reportado ao Sentry
- **WHEN** a compilação falha por erro interno inesperado (ex.: `TypeError`, `KeyError`, `AttributeError`, vazamento de extensão de *Shadow State* ou `FileNotFoundError` de recurso gerenciado), isoladamente ou misturado a erros de validação
- **THEN** o compilador levanta exceção de falha interna (não `ErroValidacaoCompilacao`), e o editor registra `logger.error` e reporta o erro ao Sentry com stacktrace e diário anexado.
