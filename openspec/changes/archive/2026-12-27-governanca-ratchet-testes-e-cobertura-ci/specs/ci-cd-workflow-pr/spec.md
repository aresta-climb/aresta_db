## ADDED Requirements

### Requirement: Validação Contínua de Cobertura de Testes no Workflow `pr-code-validator.yml`
O workflow `.github/workflows/pr-code-validator.yml` SHALL executar o Pytest com coleta de cobertura de linha e branch (`--cov` e `--cov-branch`) sobre todos os pacotes do repositório e validar o relatório JSON resultante contra o baseline de cobertura em modo *ratchet*, mantendo estritamente o contrato de código de saída `10` (`[VALIDACAO_PR]`) para falhas de cobertura e falha de ferramenta/infraestrutura sob `[ERRO_INTERNO_CI]`.

#### Scenario: PR quebra o ratchet de cobertura no CI
- **WHEN** o Pytest passar, mas o validador de cobertura detectar regressão de cobertura, arquivo novo abaixo de 100% de linha ou baseline desatualizado
- **THEN** o coletor SHALL registrar `codigo_saida=10` e falhar exclusivamente a etapa `[VALIDACAO_PR] Cobertura de Testes (Ratchet)` sem disparar `[ERRO_INTERNO_CI]`

#### Scenario: Erro interno ou ausência do relatório JSON de cobertura no CI
- **WHEN** o validador de cobertura falhar com código diferente de `0` e `10` (por exemplo, relatório ausente, JSON corrompido ou exceção inesperada)
- **THEN** o workflow SHALL falhar a etapa `[ERRO_INTERNO_CI]` preservando a observabilidade de incidentes de infraestrutura
