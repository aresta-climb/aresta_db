## ADDED Requirements

### Requirement: Monitor Diário de Atraso de Release do Editor (> 24h)
O repositório SHALL disponibilizar a biblioteca pura `scripts/monitor_release_editor_lib.py` e o workflow `.github/workflows/monitor-release-editor.yml` (`Monitor de Release do Editor`) para verificar diariamente e a cada atualização de `editor/core/version.py` na `main` se há migrações integradas na `main` há mais de 24 horas sem nova tag semântica estável `editor-v*`.

#### Scenario: Migrações da main cobertas pela última tag semântica estável `editor-v*`
- **WHEN** a maior versão de migração em `HEAD` for menor ou igual à maior versão de migração na árvore da tag semântica estável mais recente `editor-v<major>.<minor>.<patch>` (ignorando pré-releases)
- **THEN** `monitor_release_editor_lib.py` SHALL retornar `em_dia=True` e código de saída `0`

#### Scenario: Divergência dentro da janela de tolerância de 24 horas (incluindo merge de branch antiga)
- **WHEN** `HEAD` possuir migrações superiores à última tag estável `editor-v*`, mas a entrada na `main` da menor migração pendente (medida via `git log --first-parent --no-renames --diff-filter=A`) tiver ocorrido há `<= 24.0` horas em relação ao relógio UTC — mesmo que o commit original na branch de feature seja anterior a 24 horas
- **THEN** o monitor SHALL retornar `em_dia=True` com relatório informativo do tempo restante e código de saída `0`

#### Scenario: Divergência superior a 24 horas ou ausência de tag estável dispara falha monitorada
- **WHEN** a primeira migração pendente tiver entrado na `main` há mais de `24.0` horas sem tag estável `editor-v*` posterior, ou nenhuma tag estável `editor-v*` existir no repositório
- **THEN** o monitor SHALL imprimir relatório objetivo (tag atual, versão da tag, versão da `main`, migrações pendentes e horas de atraso) e retornar código de saída `1` para que o workflow falhe na `main` e acione o alerta `P0`
- **AND** assim que o corte de release atualizar `editor/core/version.py` na `main`, o gatilho `push` SHALL executar o workflow novamente e concluir com código `0` permitindo o fechamento automático do incidente
