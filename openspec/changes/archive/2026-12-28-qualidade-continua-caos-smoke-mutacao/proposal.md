# Proposal

## Why

Atualmente a campanha do Robô Caótico Qt e os Smoke Tests Pós-Build do Editor Aresta (Linux Flatpak, Windows PyInstaller e macOS ARM64/x86_64) executam apenas no momento do corte de release (`release-editor.yml`), além de os sub-workflows `build_editor_{linux,windows,macos}.yml` sempre publicarem no Cloudflare R2/Store. Também não há auditoria recorrente de Mutation Testing sobre os módulos críticos Python e arquivos modificados desde a última execução concluída.

## Governança PEA

- [x] **Dispensa PEA** — Melhoria interna de CI/CD, robustez do harness de testes e auditoria de qualidade, sem introdução de funcionalidade de produto voltada ao usuário final nem alteração de contratos em `aresta_api`.

## What Changes

- **Modo de campanha contínua (15 min diário) com validação Fail-Fast do Sentry no Robô Caótico Qt**: suportar `MODO_CAMPANHA_CONTINUA_CAOS=1` em `editor/caos/robo_caotico_exploratorio_test.py` (exigindo `REPORTAR_SENTRY_CAOS=1` e `event_id` não nulo do Sentry), criar `.github/workflows/robo-caotico-diario.yml` (15 min diário, mantendo 5 min estritos no release).
- **Smoke Pós-Build Recorrente Multiplataforma (Linux, Windows, macOS)**: adicionar input `publicar` (padrão `true`) nos 3 sub-workflows `build_editor_{linux,windows,macos}.yml` e criar `.github/workflows/smoke-pos-build-recorrente.yml` sob cadência diária condicional (executa se houver commit novo na `main` ou piso mínimo de 7 dias, sem re-executar no mesmo SHA mesmo após falha).
- **Auditor de Mutation Testing em Python AST + workflow condicional**: criar `scripts/auditor_mutacao.py` (tipado para MyPy estrito, com teste espelhado `scripts/auditor_mutacao_test.py`) avaliando sempre os 6 módulos críticos + arquivos modificados desde a última execução concluída (`--base-sha`), sob cadência diária condicional com piso semanal e limiar mínimo de 80%.

## Capabilities

### New Capabilities
- `auditoria-mutacao-db`: auditoria de Mutation Testing em Python AST sobre módulos críticos e arquivos modificados desde a última execução concluída sob cadência condicional diária com piso semanal.

### Modified Capabilities
- `robo-caotico-editor-aresta`: suportar modo contínuo diário de 15 minutos separando crashes confirmados no Sentry de falhas de infraestrutura/Sentry.
- `editor-cicd-pipeline`: permitir execução recorrente condicional de smoke pós-build multiplataforma reutilizando os sub-workflows oficiais com `publicar: false`.

## Impact

- `editor/caos/motor_robo_caotico.py`, `editor/caos/robo_caotico_exploratorio_test.py`
- `scripts/auditor_mutacao.py`, `scripts/auditor_mutacao_test.py`
- `.github/workflows/build_editor_linux.yml`, `build_editor_windows.yml`, `build_editor_macos.yml`, `robo-caotico-diario.yml`, `smoke-pos-build-recorrente.yml`, `auditoria-mutacao-recorrente.yml`
- `tests/workflow_release_editor_test.py`
