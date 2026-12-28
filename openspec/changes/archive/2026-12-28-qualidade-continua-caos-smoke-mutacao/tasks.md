# Tasks

## 1. Robô Caótico Diário Contínuo (15 min) com Fail-Fast no Sentry

- [x] 1.1 Adicionar `exigir_envio_sentry` em `MotorRoboCaoticoQt.executar_campanha` e suporte a `MODO_CAMPANHA_CONTINUA_CAOS` em `editor/caos/robo_caotico_exploratorio_test.py`, e criar `.github/workflows/robo-caotico-diario.yml` (15 min)

## 2. Smoke Pós-Build Recorrente Multiplataforma

- [x] 2.1 Adicionar input `publicar` (padrão `true`) em `build_editor_linux.yml`, `build_editor_windows.yml` e `build_editor_macos.yml` e criar `.github/workflows/smoke-pos-build-recorrente.yml`

## 3. Mutation Testing Incremental em Python AST

- [x] 3.1 Criar `scripts/auditor_mutacao.py` e `scripts/auditor_mutacao_test.py` em TDD (6 módulos críticos + `--base-sha` / `--arquivos-modificados`, MyPy estrito) e criar `.github/workflows/auditoria-mutacao-recorrente.yml`

## 4. Verificação Integral (Pytest, Ruff, MyPy e Workflows)

- [x] 4.1 Estender `tests/workflow_release_editor_test.py` e executar `uv run ruff check`, `uv run mypy` e `uv run pytest` nos módulos alterados/criados
