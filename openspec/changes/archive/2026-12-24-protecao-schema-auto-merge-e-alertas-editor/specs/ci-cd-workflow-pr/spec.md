## MODIFIED Requirements

### Requirement: Bot Validator on Pull Requests
O sistema MUST validar automaticamente Pull Requests que modifiquem o diretório `database/`, exigindo igualdade estrita (`ultima_migracao == esperada`, do tipo `int` não booleano) verificada tanto na árvore mesclada quanto diretamente no commit `head.sha` da PR, publicar a prévia compilada e o resumo de diferenças quando a validação for bem-sucedida e manter apenas um único comentário atualizado no final da Pull Request.

#### Scenario: Pull Request validation succeeds
- **WHEN** um PR for aberto ou um novo commit for adicionado em `database/` e a validação concluir sem erros
- **THEN** o workflow MUST executar a validação de cabeçalhos/licenças, conferir que `ultima_migracao` dos croquis modificados é estritamente igual à versão atual do repositório tanto na árvore de trabalho quanto em `github.event.pull_request.head.sha`, compilar as pastas modificadas e publicar os artefatos compilados e o `resumo.html` em `s3://aresta-serving/pr/<numero_pr>/`
- **AND** remover qualquer comentário anterior do bot na mesma Pull Request identificado pelo marcador invisível `<!-- aresta-pr-validator -->`
- **AND** criar um novo comentário no final da Pull Request contendo o marcador `<!-- aresta-pr-validator -->`, o resumo enxuto de contadores do diff, o código de pareamento (`pr00-0042`), o link direto para abrir no aplicativo (`https://previa.arestaclimb.com/<codigo_pr>`) e o link para o relatório visual completo (`https://previa.arestaclimb.com/resumo/<codigo_pr>`)

#### Scenario: Pull Request validation fails
- **WHEN** um PR introduzir alterações que violem licenças, falhem por exceção tipada de validação de croqui/compilação ou contenham `ultima_migracao` divergente da versão esperada (inclusive quando o merge commit do GitHub herdar a versão da `main` mas `head.sha` ainda estiver em versão anterior)
- **THEN** o validador MUST retornar código de saída dedicado `10` (`CODIGO_SAIDA_RECUSA_VALIDACAO`) e o workflow MUST falhar exclusivamente a etapa prefixada com `[VALIDACAO_PR]` para bloquear o merge sem sobrescrever artefatos no R2
- **AND** remover qualquer comentário anterior do bot identificado por `<!-- aresta-pr-validator -->` e criar um novo comentário no final da Pull Request contendo os erros de validação ou compilação

## ADDED Requirements

### Requirement: Contrato Determinístico de Código de Saída `10` e Etapas `[VALIDACAO_PR]` / `[ERRO_INTERNO_CI]`
Todos os workflows de Pull Request em `aresta_db` (`pr-db-validator.yml`, `pr-code-validator.yml` e `pr-integrator.yml`) e seus utilitários Python (`serving/pr_db_validator.py` e `serving/integrador_pr_lib.py`) SHALL separar recusas legítimas de PR de erros internos de script, compilador ou infraestrutura utilizando o código de saída `10` e etapas sentinela com os prefixos imutáveis `[VALIDACAO_PR]` e `[ERRO_INTERNO_CI]`.

#### Scenario: Recusa legítima no validador de database, código ou integrador de PR
- **WHEN** `pr_db_validator.py` detectar erro tipado de domínio (`ErroValidacaoCompilacao`, `ErroValidacaoCroqui`), erro de sintaxe YAML/UTF-8, falha SPDX ou divergência de `ultima_migracao`, Ruff/Pytest retornar código `1`, ou `integrador_pr_lib.py` detectar checks pendentes/falhos, DCO não aprovado ou conflito real de merge contra a branch base
- **THEN** o utilitário Python (ou o step coletor de Ruff/Pytest) SHALL registrar código `10` em `$GITHUB_OUTPUT` encerrando o coletor com `exit 0`
- **AND** o workflow SHALL falhar exclusivamente uma etapa cujo nome inicia por `[VALIDACAO_PR]` (sem disparar `[ERRO_INTERNO_CI]`)

#### Scenario: Erro interno, Traceback ou falha de ferramenta nos workflows de PR
- **WHEN** ocorrer exceção não tratada em Python (exit `1`), incluindo `ValueError`/`TypeError`/erro inesperado dentro de `deploy()` (que NÃO deve ser convertido em código `10`), invocação inválida (exit `2`), erro de ferramenta Ruff (`>= 2`) ou erro de coleta/crash no Pytest (`!= 0` e `!= 1`)
- **THEN** o workflow SHALL falhar uma etapa cujo nome inicia por `[ERRO_INTERNO_CI]` (exit `2`), permitindo que o `aresta-alertas-worker` abra incidente crítico `P0` imediatamente
