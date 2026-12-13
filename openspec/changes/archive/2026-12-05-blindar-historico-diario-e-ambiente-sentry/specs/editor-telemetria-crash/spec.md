# Spec Delta

## ADDED Requirements

### Requirement: Classificação Explícita do Ambiente na Inicialização da Telemetria
Ao inicializar o cliente Sentry, o sistema SHALL definir explicitamente o atributo `environment` conforme o contexto de execução ou sobrescrita por variável de ambiente, distinguindo eventos de desenvolvimento local, campanhas do Robô Caótico e builds distribuídos de produção.

#### Scenario: Classificação automática do ambiente entre produção, desenvolvimento e Robô Caótico
- **WHEN** a telemetria é inicializada sem `ARESTA_SENTRY_AMBIENTE` definida
- **THEN** o atributo `environment` do Sentry SHALL ser `robo_caotico` quando houver sessão ativa do Robô Caótico, `production` quando o processo estiver executando como pacote congelado (`sys.frozen`) e `development` quando estiver executando diretamente a partir do código-fonte Python.

#### Scenario: Sobrescrita explícita de ambiente por variável de ambiente
- **WHEN** a variável de ambiente `ARESTA_SENTRY_AMBIENTE` estiver preenchida com um identificador não vazio no momento da inicialização da telemetria
- **THEN** o cliente Sentry SHALL adotar exatamente esse valor como `environment`.
