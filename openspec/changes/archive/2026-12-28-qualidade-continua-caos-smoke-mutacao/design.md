# Design

## Context

Veja `proposal.md`. O `aresta_db` já possui `MotorRoboCaoticoQt`, `telemetria.py` (com `aguardar_envio=True` e `environment="robo_caotico"`) e os 3 sub-workflows de build multiplataforma do Editor.

## Goals / Non-Goals

**Goals:**
- Garantir modo contínuo diário de 15 min no Robô Caótico Qt com validação Fail-Fast do `event_id` retornado pelo Sentry.
- Reutilizar `build_editor_linux.yml`, `build_editor_windows.yml` e `build_editor_macos.yml` com `publicar: false` no smoke recorrente condicional.
- Criar auditor de Mutation Testing em Python AST (`scripts/auditor_mutacao.py`, zero dependências externas, 100% tipado para MyPy estrito) cobrindo 6 módulos críticos + arquivos modificados desde a última execução concluída.

**Non-Goals:**
- Não alterar o bloqueio estrito do `release-editor.yml` (5 min).
- Não adicionar dependências de terceiros em `pyproject.toml`.

## Decisions

1. **Validação Fail-Fast no Sentry do Robô Caótico**: adicionar `exigir_envio_sentry: bool = False` em `MotorRoboCaoticoQt.executar_campanha` (ativado quando `MODO_CAMPANHA_CONTINUA_CAOS=1`), lançando `RuntimeError` caso `capturar_crash_robo_caotico` retorne `None`.
2. **Desacoplamento mínimo de publicação nos builds desktop**: input `publicar` (padrão `true`) condicional apenas nos passos de empacotamento/upload pós-smoke e no job `publicar_macos`, preservando 100% do comportamento de release.
3. **Mutação por `ast` da stdlib Python**: gera mutações determinísticas em operadores de comparação (`==`/`!=`, `>=`/`>`, `<=`/`<`), booleanos (`and`/`or`, `True`/`False`), e restaura o arquivo em `try/finally`.

## Risks / Trade-offs

- [MyPy estrito no `aresta_db`] → `scripts/auditor_mutacao.py` será validado diretamente com `uv run mypy`.
