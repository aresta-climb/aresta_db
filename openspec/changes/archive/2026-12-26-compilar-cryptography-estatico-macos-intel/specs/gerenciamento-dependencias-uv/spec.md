# Spec Delta

## MODIFIED Requirements

### Requirement: Versionamento de Lockfile Determinístico Multiplataforma
O repositório MUST manter um arquivo `uv.lock` versionado no Git contendo as versões exatas de todas as dependências transitivas resolvidas para Windows, Linux e macOS (Apple Silicon e Intel), utilizando resolução única de `cryptography>=50.0.0` sem bifurcação legada para versões vulneráveis (`<=48.0.1`).

#### Scenario: Resolução multiplataforma com marcadores de sistema
- **WHEN** o comando `uv lock` é executado
- **THEN** o arquivo `uv.lock` é gerado contendo a resolução completa para plataformas `win32`, `linux` e `darwin`, incluindo pacotes específicos do Windows e Linux sem quebrar em outros sistemas operacionais.

#### Scenario: Resolução unificada de cryptography sem entrada legada
- **WHEN** `pyproject.toml` e `uv.lock` são auditados
- **THEN** o grupo `editor` declara `cryptography>=50.0.0` sem marcador de exceção `<=48.0.1` para macOS `x86_64`
- **AND** o arquivo `uv.lock` contém exatamente uma única entrada resolvida do pacote `cryptography` em versão `>=50.0.0`, eliminando alertas de segurança em versões obsoletas.
