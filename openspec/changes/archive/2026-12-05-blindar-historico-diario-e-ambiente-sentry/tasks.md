# Tasks

## 1. Blindagem do Histórico e Diário em Modo Somente Pendente

- [x] 1.1 Escrever testes comportamentais em `editor/core/historico_test.py` (fase Red) cobrindo a limpeza de comandos órfãos no ramo de refazer ao chamar `carregar_diario_salvo()` com diário salvo vazio, a reversão auto-contida pós-salvamento (`desfazer_salvo` + novo ramo) em `apenas_pendente=True` e o esvaziamento de `diario_pendente.bin` ao refazer até o índice salvo, verificando a falha inicial dos novos cenários via `uv run pytest editor/core/historico_test.py`
- [x] 1.2 Implementar em `editor/core/historico.py` (fases Green e Refactor) a captura em memória da base salva efêmera, a gravação de entradas `desfazer_salvo` em `apenas_pendente=True` e sua execução reversa em `restaurar_do_diario()`, verificando 100% de cobertura comportamental em `editor/core/historico.py` via `uv run pytest editor/core/historico_test.py --cov=editor.core.historico --cov-branch`

## 2. Isolamento do Histórico na Janela Principal sem Diário

- [x] 2.1 Adicionar teste comportamental em `editor/legacy_views/area_principal_test.py` (fase Red) verificando que `JanelaPrincipal.carregar_croqui()` limpa `self.historico` quando `workspace.obter_diario()` retorna `None` e implementar a limpeza incondicional em `editor/legacy_views/area_principal.py` (fase Green), validando via `uv run pytest editor/legacy_views/area_principal_test.py -k historico`

## 3. Classificação Automática de Ambiente na Telemetria Sentry

- [x] 3.1 Escrever testes comportamentais em `editor/core/telemetria_test.py` (fase Red, substituindo mocks nos testes de inicialização tocados pelo cliente real `sentry_sdk` sem rede) validando `resolver_ambiente_telemetria()` e `inicializar_telemetria()` para `development`, `production` (`sys.frozen`), `robo_caotico` e `ARESTA_SENTRY_AMBIENTE`, verificando a falha inicial via `uv run pytest editor/core/telemetria_test.py`
- [x] 3.2 Implementar `resolver_ambiente_telemetria()` e a passagem de `environment` para `sentry_sdk.init()` em `editor/core/telemetria.py` (fases Green e Refactor), verificando a aprovação integral via `uv run pytest editor/core/telemetria_test.py`

## 4. Verificação Integrada de Regressão, Tipagem e Estilo

- [x] 4.1 Executar a suíte de regressão do Robô Caótico (`uv run pytest editor/caos/regressao_caminhos_test.py`), checagem estática de tipos (`uv run mypy editor/core/historico.py editor/core/telemetria.py editor/legacy_views/area_principal.py`) e lint/formatação (`uv run ruff check` e `uv run ruff format --check` nos arquivos alterados), garantindo zero falhas ou avisos

## Workflow follow-up

- Sincronizar as delta specs com `openspec/specs/` (`editor-diario-recuperacao`, `editor-area-principal`, `editor-telemetria-crash`), validar com `openspec validate --specs` e arquivar a change `blindar-historico-diario-e-ambiente-sentry`.
- Realizar commit assinado (DCO) contendo apenas os arquivos da change (`Fixes #110`), fazer push para `origin/main` e fechar/resolver as issues já corrigidas (`#107` e `#112`).
