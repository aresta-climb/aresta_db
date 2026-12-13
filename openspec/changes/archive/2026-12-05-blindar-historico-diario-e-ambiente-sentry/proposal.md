# Proposal

## Why

A investigação das issues `#110` e `#112` revelou brechas residuais na sincronização entre `GerenciadorHistorico`, `GerenciadorDiario` e o ciclo de recarregamento da `JanelaPrincipal` — especificamente a emissão de marcadores `recuo_salvo` órfãos no modo `apenas_pendente=True` (`LocalRepoWorkspace`, onde `diario_salvo.bin` não existe) e a ausência de limpeza de `self.historico` quando `carregar_croqui()` opera sem `GerenciadorDiario`, capazes de corromper índices `repeated` no `undo`/`redo`. Além disso, `inicializar_telemetria()` não classifica o atributo `environment` no Sentry, reportando execuções locais em desenvolvimento a partir do código-fonte como `production` e gerando alertas indevidos.

## What Changes

- Formalizar e cobrir com testes unitários comportamentais a limpeza incondicional da pilha `QUndoStack` no início de `GerenciadorHistorico.carregar_diario_salvo()`, inclusive quando `diario_salvo.bin` está vazio e existem comandos órfãos no ramo de `redo`.
- Suportar recuo pós-salvamento fiel no modo `apenas_pendente=True` (`LocalRepoWorkspace`): reter em memória a linha de base salva da sessão ativa em `GerenciadorHistorico`, emitir registros auto-contidos `desfazer_salvo` (em vez de `recuo_salvo` dependente de `diario_salvo.bin`) quando o usuário desfizer abaixo do ponto salvo, revertê-los via `undo()` em `restaurar_do_diario()` antes de reaplicar novas edições e esvaziar `diario_pendente.bin` ao retornar ao índice limpo.
- Garantir em `JanelaPrincipal.carregar_croqui()` a limpeza de `self.historico` também quando `workspace.obter_diario()` retornar `None`, eliminando qualquer sobrevivência de comandos ligados a uma instância descartada de `CroquiModel`.
- Configurar explicitamente o parâmetro `environment` no `sentry_sdk.init()` em `editor/core/telemetria.py` (`production` em binários congelados `sys.frozen`, `robo_caotico` durante campanhas do Robô Caótico, `development` em execuções locais de código-fonte e override opcional por `ARESTA_SENTRY_AMBIENTE`), refatorando os testes legados que utilizavam `MagicMock` em `telemetria_test.py` quando tocados.

## Capabilities

### New Capabilities

### Modified Capabilities
- `editor-diario-recuperacao`: Especifica a limpeza prévia da `QUndoStack` mesmo com `diario_salvo.bin` vazio e a persistência/recuperação auto-contida de recuos pós-salvamento no modo `apenas_pendente=True` sem depender de `diario_salvo.bin`.
- `editor-area-principal`: Especifica que o recarregamento do croqui na `JanelaPrincipal` limpa incondicionalmente o histórico global mesmo em workspaces desprovidos de `GerenciadorDiario`.
- `editor-telemetria-crash`: Especifica a distinção automática de `environment` (`production`, `development`, `robo_caotico` ou `ARESTA_SENTRY_AMBIENTE`) na inicialização do cliente Sentry.

## Impact

- `editor/core/historico.py` e `editor/core/historico_test.py`
- `editor/legacy_views/area_principal.py` e `editor/legacy_views/area_principal_test.py`
- `editor/core/telemetria.py` e `editor/core/telemetria_test.py`
- Especificações em `openspec/specs/editor-diario-recuperacao/`, `openspec/specs/editor-area-principal/` e `openspec/specs/editor-telemetria-crash/`
