## MODIFIED Requirements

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

### Requirement: Logging Estruturado Integrado
O módulo `editor/` SHALL utilizar `editor/core/registro_log.py` para saída sanitizada em console integrada ao Sentry. Registros `INFO`/`WARNING` SHALL gerar apenas breadcrumbs sem abrir issue, enquanto `ERROR`/`CRITICAL` SHALL gerar evento no Sentry com anexo automático do diário e paridade com o Robô Caótico. O uso de `print(...)` fora de pontos CLI explícitos SHALL ser proibido.

#### Scenario: Registro de ações do usuário em breadcrumbs
- **WHEN** o editor executa `logger.info("Sincronização iniciada com branch %s", branch)` ou `logger.warning(...)`
- **THEN** a mensagem é emitida de forma sanitizada no console e adicionada como breadcrumb no Sentry sem criar issue de erro.

#### Scenario: Registro de erro via logger anexa diário automaticamente no Sentry
- **WHEN** qualquer módulo do editor registra `logger.error(...)` ou `logger.critical(...)` com o diário transacional ativo
- **THEN** o evento enviado ao Sentry pela `LoggingIntegration` SHALL conter automaticamente os anexos `diario_pendente.bin` e `diario_salvo.bin` (quando existentes e não vazios), sem duplicação de anexos.

## ADDED Requirements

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
