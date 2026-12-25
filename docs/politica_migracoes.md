# Política de Migrações de Dados do Aresta

Esta documentação estabelece as diretrizes e regras inegociáveis para a criação de scripts de migração na pasta `aresta_db/migracoes/`. Como o formato dos dados dos croquis baseia-se fortemente em arquivos YAML (Markdown Frontmatter) espalhados pelo repositório, qualquer alteração estrutural no Protobuf que resulte em "Breaking Changes" precisa ser retroativamente aplicada aos dados por meio de scripts de migração automatizados.

## 1. Localização e Nomenclatura

Todos os scripts de migração devem ser arquivos `.py` salvos no diretório `aresta_db/migracoes/`.
A nomenclatura deve OBRIGATORIAMENTE seguir o padrão sequencial:
`XXXX_nome_descritivo.py`

Onde `XXXX` é um número de 4 dígitos, zero-padded, sequencial (ex: `0001_migrar_secoes.py`, `0002_centralizar_map_references.py`).

A cada novo script, o desenvolvedor ou o agente autônomo deve analisar os arquivos já existentes e usar o próximo número disponível.

## 2. Paradigma TDD Obrigatório

A criação de migrações envolve alteração massiva dos dados em disco. Para mitigar o risco de corrupção ou perda de informações, é **Inegociável** que toda migração seja desenhada com base em TDD (*Test-Driven Development*).

### Regras do Ciclo:
1. **Red**: O arquivo de teste (ex: `0002_centralizar_map_references_test.py`) DEVE ser escrito ANTES do script de migração em si. Os testes falharão na primeira execução.
2. **Green**: O script de migração deve ser implementado focado única e exclusivamente em fazer os testes passarem.
3. **Refactor**: Opcionalmente o código da migração é limpo, garantindo que os testes continuem passando.

## 3. Cobertura de Testes (100% Coverage)

Scripts de migração não possuem margem para erros ou *edge cases* não testados. Portanto:
- A validação contínua e integração contínua rejeitarão qualquer script de migração que não atinja **100% de cobertura de código (Line Coverage)**.
- Recomenda-se criar suítes de testes que simulem o estado antes da migração (inclusive arquivos formatados fora do padrão e com comentários arbitrários) e validem detalhadamente o estado após a migração.
- Sempre verifique a cobertura usando: `pytest --cov=aresta_db/migracoes/<nome_da_migracao>.py aresta_db/migracoes/<nome_do_teste>.py`

## 4. Preservação de Comentários (ruamel.yaml)

Os arquivos YAML do projeto muitas vezes contêm anotações ou comentários deixados por editores e ferramentas. A biblioteca padrão `yaml` do Python descarta comentários durante o parsing. Para operações de leitura e escrita nos arquivos do banco de dados, os scripts de migração DEVEM utilizar a biblioteca `ruamel.yaml` em "RoundTrip mode", que garante a integridade completa dos comentários não estruturados originais.

## 5. Abordagem "Library-First"

A lógica de manipulação e transformação de dados DEVE ser desacoplada da rotina de iteração do CLI. O script deve expor funções puras (ex: `transformar_yaml_setor(yaml_dict)`) que recebem os dados carregados em memória e retornam os dados alterados. Isso simplifica o TDD, viabilizando testar a migração passando dicionários diretos, sem a necessidade constante de fazer Mocks custosos do `FileSystem`. Apenas os testes de integração deverão testar os fluxos de leitura e gravação em disco.

## 6. Migrações de Escopo "Database-Only" (`AFETA_VERSAO_SERVING = False`)

Por padrão, a versão do catálogo de serving consumida pelo aplicativo móvel (`kDataVersion`) é calculada dinamicamente pelo maior prefixo numérico dos scripts em `aresta_db/migracoes/` (ex: `0004` &rarr; `v4`).

No entanto, quando uma migração afeta exclusivamente a estrutura de dados interna do repositório Git (arquivos `.md` e `croqui.yaml` na pasta `database/` ou formato de croquis experimentais) e o compilador `deploy_generated.py` preserva 100% de compatibilidade binária com os clientes móveis legados em produção, a migração **DEVE declarar explicitamente**:

```python
AFETA_VERSAO_SERVING: bool = False
```

### Regras para Migrações Database-Only:
1. **Isolamento de Serving**: O script `serving/update_serving.py` inspeciona a constante `AFETA_VERSAO_SERVING` via AST e ignora a migração no cálculo de `get_db_version()`. A versão pública de serving permanece inalterada (ex: `v4`), impedindo que usuários em áreas remotas tenham seus dados locais invalidados ou bloqueados.
2. **Registro de Execução**: O motor de migração (`aplicar_migracoes()`) executa a migração normalmente e atualiza `ultima_migracao: N` no cabeçalho de cada `croqui.yaml`.
3. **Retrocompatibilidade Obrigatória**: Migrações marcadas com `AFETA_VERSAO_SERVING = False` só são permitidas se o compilador `deploy_generated.py` mantiver o preenchimento de todos os campos legados esperados pela versão atual de serving do aplicativo móvel.

## 7. Proteção de Schema, Tags `schema-v{N}` e Monitor de Release 24h (PEA-0043)

Para impedir que binários mais antigos do Aresta Editor baixem dados em formato futuro ou abram Pull Requests corrompidas durante a janela de publicação de uma nova versão (ex.: fila da Microsoft Store):

1. **Versão Embutida e Guarda *Fail-Fast***: O Aresta Editor empacotado (`sys.frozen`) conhece exclusivamente as migrações embutidas em seu próprio binário (`migracoes/`). Ao tentar abrir ou importar um croqui com `ultima_migracao > versao_editor`, o Editor bloqueia imediatamente (`ErroSchemaIncompativel`) com instrução clara de atualização.
2. **Tags Automáticas `schema-v{N}`**: Sempre que uma nova migração entra em `main`, o workflow `.github/workflows/etiquetar-schema-migracao.yml` (`scripts/etiquetar_schema_lib.py`) cria de forma idempotente uma tag anotada `schema-v{N}` no último commit íntegro da versão anterior `N`. Editores mais antigos posicionam `refs/heads/main` nessa tag (com plano B via API de commits do GitHub + alerta no Sentry) de forma transparente.
3. **Validação Estrita de Schema em PRs**: O validador `serving/pr_db_validator.py` exige `ultima_migracao == esperada` (`int` não booleano) tanto no *working tree* quanto diretamente no blob `head.sha` da PR (bloqueando *bypass* via `refs/pull/N/merge`). PRs defasadas ou em conflito são reconciliadas automaticamente pela automação `triagem-de-feedbacks` em um único merge commit *fast-forward* (marcando `ia:pr-reconciliada`).
4. **Monitor Diário de Release do Editor (> 24h)**: O workflow `.github/workflows/monitor-release-editor.yml` (`scripts/monitor_release_editor_lib.py`) roda diariamente às `12h UTC` (e em pushes de `editor/core/version.py`). Ele compara a última tag estável `editor-vX.Y.Z` (ignorando pré-releases) com `HEAD` usando `git log --first-parent --no-renames --diff-filter=A`. Se uma nova migração estiver na `main` há mais de **24 horas** sem uma nova tag estável do Editor, o workflow falha (`exit 1`) disparando alerta de produção para corte de release.

## 8. Convenção de Código de Saída `10` e Prefixos `[VALIDACAO_PR]` / `[ERRO_INTERNO_CI]`

Para separar recusas legítimas de Pull Requests (que **não** devem abrir issues de emergência de produção) de bugs/falhas reais de infraestrutura no CI:

- **Código de saída `10` (`CODIGO_SAIDA_RECUSA_VALIDACAO`)**: Reservado para recusas esperadas de validação de PR em `serving/pr_db_validator.py`, `serving/integrador_pr_lib.py`, Ruff e Pytest.
- **Passos Sentinela nos Workflows de PR**: Os workflows `.github/workflows/pr-db-validator.yml`, `.github/workflows/pr-code-validator.yml`, `.github/workflows/pr-integrator.yml` e o workflow reutilizável de governança coletam o código de saída com `exit 0` e falham exclusivamente em passos nomeados com:
  - `[VALIDACAO_PR] ...` quando `codigo_saida == 10` (ignorado pelo monitor de falhas de CI no `aresta_backend`);
  - `[ERRO_INTERNO_CI] ...` para qualquer outro código não zero (dispara alerta P0 real).

