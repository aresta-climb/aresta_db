# Proposal

## Why

Três bugs abertos afetam diretamente a confiabilidade do Editor Aresta, do Robô Caótico e do CI em Linux:

1. **Issue #134 e ponto cego de observabilidade na compilação**: os datasets sintéticos da fábrica do Robô Caótico (`normal` e `toxico`) geram imagens `.png`, que são rejeitadas pelo compilador, fazendo a compilação disparada pelo Robô Caótico falhar com `RuntimeError` (Sentry `ARESTA-EDITOR-1J`). Pior ainda, durante a investigação descobriu-se que a detecção de erro de validação de compilação em `editor/core/workspace.py` usa comparação genérica de substring (`"erro durante a compilação do croqui"` / `"erros durante o deploy"`), engolindo silenciosamente **100% das exceções reais do compilador** (bugs internos como `TypeError`/`KeyError`/`AttributeError`, vazamentos de *Shadow State* e `FileNotFoundError` de recursos gerenciados) e escondendo-as do Sentry.
2. **Issues #142 e #144 (`SIGSEGV` intermitente `exit code 139` no CI Linux)**: após a introdução do subsistema ACP no PR #141, a suíte unitária em Linux passou a sofrer falhas de segmentação intermitentes em `QEventLoop`/`app.processEvents()` por quatro defeitos combinados de ciclo de vida C++/Qt: emissão de sinais Qt (`list`/`object`) a partir de `threading.Thread` nativas (`QAdoptedThread` sem `@Slot` nem `QueuedConnection`), ciclo de referência de ~123 objetos em `GerenciadorAgenteIa`/`ClienteAcp` mantendo `QMetaCallEvent` pendentes até o GC posterior, `TelaDeAbertura.closeEvent()` inoperante no teardown de testes, e vazamento acumulado de dezenas de janelas *top-level* e instâncias de `GerenciadorAgenteIa` em `editor/main_test.py`.

**Governança PEA**: **Dispensa PEA** — trata-se exclusivamente de correções de bugs abertos (`#134`, `#142`, `#144`), restauração de observabilidade obrigatória no Sentry e saneamento interno de ciclo de vida Qt/ACP sem criação de novas funcionalidades nem alteração de contratos públicos (conforme Princípio XI do `AGENTS.md`).

## What Changes

- **Exceções tipadas de validação vs. bugs internos na compilação**:
  - Introduzir `ErroValidacaoCroqui(ValueError)` em `scripts/preparar_submissao_lib.py` exclusivamente para erros genuínos de validação de conteúdo/schema do croqui (ex.: formato PNG proibido, POIs inválidos, UIDs obrigatórios inválidos, estrutura YAML/Protobuf inválida).
  - Introduzir `ErroValidacaoCompilacao(RuntimeError)` em `scripts/deploy_generated.py`, levantada somente quando **todas** as exceções agregadas no `deploy()` forem `ErroValidacaoCroqui`. Vazamentos de *Shadow State*, `FileNotFoundError` em recursos gerenciados e quaisquer bugs internos permanecem como `RuntimeError` comum (preservando `__cause__`).
  - Preservar o tipo `ErroValidacaoCompilacao` em `GerenciadorCroquiExperimental.compilar_croqui()` e substituir a heurística de substring em `eh_erro_validacao_compilacao_croqui()` por verificação estrita de tipo (`isinstance` com inspeção de `__cause__`).
  - Garantir que apenas erros genuínos de validação fiquem em `WARNING` + painel de compilação local, enquanto 100% dos erros internos do compilador sejam reportados ao Sentry via `reportar_erro()` + `logger.error()`.
- **Datasets sintéticos do Robô Caótico compiláveis em WebP**:
  - Atualizar `editor/caos/fabrica_dataset_caos.py` para gerar imagens sintéticas `.webp` válidas nos datasets `normal` e `toxico`, mantendo os cenários extremos do perfil `toxico` (como `micro_4x4.webp`).
  - Atualizar `editor/caos/fabrica_dataset_caos_test.py` para realmente executar `compilar_croqui()` em ambos os datasets e validar o artefato `compilado.binarypb`.
- **Ciclo de vida seguro de threads Qt, sinais, desconexão e teardown no subsistema ACP, `TelaDeAbertura` e `ControladorAplicativo`**:
  - Substituir todas as `threading.Thread` que emitem sinais Qt em `editor/ia/cliente_acp.py`, `editor/ia/gerenciador_agente_ia.py` e `editor/views/painel_agente_ia.py` por subclasses dedicadas de `QThread` (eliminando `QAdoptedThread` e emissores sem pai).
  - Decorar todos os slots cross-thread com `@Slot(...)`, conectar explicitamente com `Qt.ConnectionType.QueuedConnection`, desconectar todos os sinais e quebrar ciclos de referência (`_AdaptadorClienteSdk`, conexões de `ClienteAcp` e workers) em `encerrar()`/`_limpar_recursos()`, adicionando `closeEvent()` em `WidgetPainelAgenteIa` e `PainelAgenteIa`.
  - Extrair e acionar `encerrar()` determinístico em `TelaDeAbertura` (parando timer, desconectando e aguardando `TarefaAssincrona`, encerrando OAuth) e garantir fechamento explícito das janelas nos testes de `tela_de_abertura_test.py`.
  - Garantir que `ControladorAplicativo.encerrar_servidores_locais()` encerre e desvincule o `GerenciadorAgenteIa` próprio criado com `parent=self.app`, e que `editor/main_test.py` encerre todas as janelas *top-level* e controladores criados em cada teste sem deixar objetos zumbis em `QApplication`.

## Capabilities

### New Capabilities

_(Nenhuma nova capacidade; todas as mudanças refinam especificações existentes.)_

### Modified Capabilities

- `editor-telemetria-crash`: Distinguir erros genuínos de validação de conteúdo do croqui (`ErroValidacaoCroqui` / `ErroValidacaoCompilacao`) de falhas internas do compilador, garantindo que somente erros genuínos de validação permaneçam como `WARNING` sem issue e que 100% dos erros internos do compilador (bugs, `FileNotFoundError` em recursos gerenciados e vazamentos de *Shadow State*) sejam reportados ao Sentry.
- `robo-caotico-editor-aresta`: Exigir que os datasets sintéticos `normal` e `toxico` da fábrica utilizem imagens `.webp` válidas e compilem sem erros via `compilar_croqui()`.
- `editor-agente-ia-acp`: Exigir operação exclusiva via `QThread` gerenciada pelo Qt com slots `@Slot` e `Qt.ConnectionType.QueuedConnection` para sinalização cross-thread, desconexão completa sem ciclos de referência em `encerrar()`, tratamento de `closeEvent()` nos painéis e liberação determinística de `GerenciadorAgenteIa` pelo controlador do aplicativo.

## Impact

- **Compilador e observabilidade**: `scripts/preparar_submissao_lib.py`, `scripts/deploy_generated.py`, `editor/core/croqui_experimental.py`, `editor/core/workspace.py`, `editor/core/worker.py` e seus arquivos `*_test.py`.
- **Robô Caótico**: `editor/caos/fabrica_dataset_caos.py` e `editor/caos/fabrica_dataset_caos_test.py`.
- **Subsistema ACP, UI e ciclo de vida Qt**: `editor/ia/cliente_acp.py`, `editor/ia/gerenciador_agente_ia.py`, `editor/views/painel_agente_ia.py`, `editor/views/tela_de_abertura.py`, `editor/main.py` e seus respectivos `*_test.py` (além de `editor/ia/README.md` se necessário).
- **CI e Regressões**: Elimina a falha #134 no Robô Caótico, fecha o ponto cego do compilador no Sentry e elimina a causa-raiz dos `SIGSEGV` intermitentes (`#142` e `#144`) no CI Linux, reduzindo também o tempo excessivo de `estilo_test.py` causado por widgets *top-level* vazados.
