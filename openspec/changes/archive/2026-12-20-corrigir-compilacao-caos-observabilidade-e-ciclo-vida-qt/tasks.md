# Tasks

## 1. Exceções tipadas na compilação e restauração da observabilidade no Sentry (#134)

- [x] 1.1 Introduzir `ErroValidacaoCroqui(ValueError)` em `scripts/preparar_submissao_lib.py` exclusivamente para erros genuínos de validação de conteúdo/schema do croqui (PNG proibido, POIs inválidos, UIDs obrigatórios inválidos, estrutura YAML/Protobuf inválida) e validar com testes TDD em `scripts/preparar_submissao_lib_test.py` atingindo 100% de cobertura nas ramificações alteradas.
- [x] 1.2 Introduzir `ErroValidacaoCompilacao(RuntimeError)` em `scripts/deploy_generated.py` levantando-a apenas quando todas as exceções do `deploy()` forem `ErroValidacaoCroqui` (mantendo vazamento de *Shadow State*, `FileNotFoundError` e bugs internos como `RuntimeError` com `__cause__`), validando em TDD com `scripts/deploy_generated_test.py`.
- [x] 1.3 Preservar `ErroValidacaoCompilacao` em `editor/core/croqui_experimental.py`, substituir a heurística de substring em `eh_erro_validacao_compilacao_croqui()` (`editor/core/workspace.py`) por checagem tipada (`isinstance` + `__cause__`) e validar via TDD em `editor/core/croqui_experimental_test.py`, `editor/core/workspace_test.py` e `editor/core/worker_test.py` que erros genuínos ficam em `WARNING` sem Sentry e erros internos vão ao Sentry (`reportar_erro`) + `logger.error`.
- [x] 1.4 Atualizar `editor/caos/fabrica_dataset_caos.py` para gerar imagens `.webp` válidas nos datasets `normal` e `toxico`, e atualizar `editor/caos/fabrica_dataset_caos_test.py` para executar `compilar_croqui()` de fato em ambos os datasets e verificar `compilado.binarypb`.

## 2. Ciclo de vida seguro de `QThread`, sinais, desconexão e teardown Qt/ACP (#142 e #144)

- [x] 2.1 Substituir `threading.Thread` por subclasse de `QThread` em `editor/ia/cliente_acp.py`, quebrar o ciclo de referência com `_AdaptadorClienteSdk` em `encerrar()` e verificar em `editor/ia/cliente_acp_test.py` (incluindo coleta imediata sem ciclos de referência e cobertura de 100%).
- [x] 2.2 Substituir `threading.Thread` em `editor/ia/gerenciador_agente_ia.py` (`WorkerGeracaoResumoPr` e `aquecer_se_configurado`) por subclasses dedicadas de `QThread`, decorar todos os slots cross-thread com `@Slot(...)`, conectar com `Qt.ConnectionType.QueuedConnection` e desconectar integralmente em `encerrar()`/`_limpar_recursos()`, validando em `editor/ia/gerenciador_agente_ia_test.py` (incluindo teste de ausência de ciclos de referência).
- [x] 2.3 Substituir `threading.Thread` em `editor/views/painel_agente_ia.py` (`carregar_catalogo_async` e `_instalar_agente_async`) por subclasses dedicadas de `QThread`, decorar slots com `@Slot(...)` + `QueuedConnection`, implementar `closeEvent()` em `WidgetPainelAgenteIa` e `PainelAgenteIa` chamando `encerrar()` com desconexão limpa e `wait`, e atualizar `editor/views/painel_agente_ia_test.py` (incluindo aguardar entrega dos sinais na thread principal e testes de `closeEvent`/coleta sem ciclos).
- [x] 2.4 Reforçar `editor/views/tela_de_abertura.py` com `@Slot(...)` + `QueuedConnection` nas tarefas assíncronas e método determinístico `encerrar()` acionado por `closeEvent()`, garantindo em `editor/views/tela_de_abertura_test.py` fechamento explícito das instâncias criadas e cobertura de 100%.
- [x] 2.5 Garantir em `editor/main.py` que `ControladorAplicativo.encerrar_servidores_locais()` encerre e desvincule de `QApplication` o `GerenciadorAgenteIa` criado internamente, e corrigir o teardown de `editor/main_test.py` para encerrar todas as janelas *top-level* e controladores criados verificando zero vazamento de `TLW` e `GerenciadorAgenteIa`.

## 3. Verificação de integração local e conformidade

- [x] 3.1 Executar suítes de qualidade e integração (`ruff check`, `ruff format --check`, `tests/tipagem_estatica_test.py`, `scripts/validador_cabecalhos_test.py`, `editor/arquitetura_mvc_test.py`, `editor/caos/robo_caotico_exploratorio_test.py`, `editor/caos/regressao_caminhos_test.py`), sonda de vazamento em `-n 0` (`TLW == 0`, `GerenciadorAgenteIa == 0`) e suíte completa `uv run pytest`.

## Workflow follow-up

- Arquivar a change OpenSpec sincronizando os deltas para `openspec/specs/`.
- Criar commit assinado (`git commit -s`), fazer push da branch e abrir PR referenciando `Fixes #134`, `Fixes #142`, `Fixes #144` com `[x] Dispensa PEA`.
- Validar todos os checks do CI Linux no PR (incluindo re-execução para confirmar eliminação de `SIGSEGV`) e efetuar merge na `main`, removendo a worktree temporária ao final.
