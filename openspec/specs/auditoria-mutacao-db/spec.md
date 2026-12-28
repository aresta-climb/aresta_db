# auditoria-mutacao-db Specification

## Purpose

Avaliar continuamente a qualidade dos testes comportamentais do `aresta_db` nos módulos críticos de integração, migração, compilação e telemetria e nos arquivos Python modificados desde a última execução concluída, via mutação determinística por AST sob cadência condicional diária com piso semanal.

## Requirements

### Requirement: Auditoria de Mutation Testing Incremental em Python AST
O repositório SHALL manter `scripts/auditor_mutacao.py` (tipado para MyPy estrito, com teste espelhado `scripts/auditor_mutacao_test.py`) e `.github/workflows/auditoria-mutacao-recorrente.yml` avaliando sempre os 6 módulos críticos acrescidos automaticamente dos arquivos `.py` modificados com teste espelhado 1:1 (`--base-sha`), sob cadência diária condicional com piso mínimo de 7 dias e limiar mínimo de `80%`.

#### Scenario: Auditor AST combina módulos críticos e arquivos modificados restaurando o arquivo original
- **WHEN** `scripts/auditor_mutacao.py` recebe `--base-sha` ou `--arquivos-modificados` e executa os mutantes via `pytest` restaurando o código original em `finally`
- **THEN** reporta o Mutation Score global e cada mutante sobrevivente, retornando `0` se score `>= 80%` e `1` caso contrário
