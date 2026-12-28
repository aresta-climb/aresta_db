## ADDED Requirements

### Requirement: Modo de Campanha Contínua Diária (15 min) com Verificação Fail-Fast do Sentry
O workflow `.github/workflows/robo-caotico-diario.yml` SHALL executar diariamente por 15 minutos (`900s`) com `MODO_CAMPANHA_CONTINUA_CAOS=1` e `REPORTAR_SENTRY_CAOS=1`, confirmando retorno não nulo de `event_id` no Sentry em modo Fail-Fast e falhando o job de CI somente em erro de infraestrutura, falha no envio ao Sentry ou número insuficiente de sementes (enquanto `release-editor.yml` mantém 5 minutos bloqueantes).

#### Scenario: Crash confirmado no Sentry durante campanha diária contínua não falha o CI
- **WHEN** `robo_caotico_exploratorio_test.py` executa com `MODO_CAMPANHA_CONTINUA_CAOS=1` e `REPORTAR_SENTRY_CAOS=1` e cada falha inédita é enviada e confirmada no Sentry
- **THEN** o teste salva as receitas JSON para artifact/summary e conclui sem falhar o job de CI

#### Scenario: Modo contínuo sem Sentry habilitado falha imediatamente
- **WHEN** `robo_caotico_exploratorio_test.py` executa com `MODO_CAMPANHA_CONTINUA_CAOS=1` e `REPORTAR_SENTRY_CAOS=0`
- **THEN** o teste falha imediatamente em modo Fail-Fast
