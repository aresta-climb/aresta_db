# Design — Catálogo de Picos Parceiros e Publicação no Serving (`PMA-0068`)

## Context

Veja `proposal.md` para a motivação de produto, escopo da Onda 2 da `PMA-0068` e as decisões complementares confirmadas pelo mantenedor em 2027-01-02 (licença **ODbL 1.0** para `parceiros/*.yaml` e escopo geográfico global bloqueando os 9 países restritos do `WeatherNext 3`).

Restrições estruturais verificadas no código real do `aresta_db`:
1. `scripts/deploy_generated.py:deploy()` é invocado diretamente pelo Editor Desktop (`editor/core/workspace.py:314,445`, `editor/core/croqui_experimental.py:300`) e pelo agente de feedbacks (`serving/agente_feedback/orquestrador_resolucao_feedback.py:219`) — portanto `deploy()` **não** pode varrer `parceiros/` nem falhar por dados de parceiros.
2. Em `database/*/croqui.yaml`, `localizacao.latitude` e `localizacao.longitude` são armazenados como **inteiros E7** (`graus * 10^7`, ex.: `-177097617`); dos 44 croquis atuais em `database/`, 32 são publicados com `localizacao`, 4 são rascunhos (`publicar_croqui` ausente/`false`) com `localizacao` e 8 são rascunhos sem `localizacao`.
3. `serving/update_serving.py` executa com `python3` puro no `deploy.yml` (sem `google.protobuf`), verificado por `test_update_serving_importa_sem_google_protobuf_e_sem_gerar_malha_estrada_lib` em `serving/update_serving_test.py`. O `sparse-checkout` do `deploy.yml` já inclui `aresta_api`, e `aresta_api/openapi/generated/python/serving.py` é Python puro sem dependência de `google.protobuf`.
4. `geoespacial/cliente_terrarium.py` expõe `ClienteTerrarium.baixar_grade_elevacao(envelope: CaixaGeografica)` (com `ClienteTerrariumFake` em `geoespacial/cliente_terrarium_fake.py`) acessando o bucket público AWS Terrarium (`z=14`) sem credenciais.
5. `tests/contrato_importacao_nanoid_test.py` exige `nanoid` exclusivamente em `scripts/gerenciar_uids_lib.py`; `tests/governanca_testes.py` impõe tolerância zero para mocks, `monkeypatch.setattr`, `._*()`, `# pragma: no cover` e `except` amplos silenciosos; `tests/validador_cobertura.py` exige 0 linhas descobertas em todo arquivo novo e zero regressão em `tests/baseline_cobertura.json`.
6. `openspec/specs/deploy-manifest-sync/spec.md` possui atualmente um cabeçalho legado inválido (`## ADDED Requirements` na linha 1) e referência antiga a `arquivos_serving.binarypb`, o que precisa ser normalizado antes do arquivamento da change.

## Goals / Non-Goals

**Goals:**
- Estabelecer `parceiros/<origem>.yaml` (ODbL 1.0) isolado de `database/`, com schema YAML estrito e proibição explícita de `residencia_camera`.
- Implementar validação cruzada bidirecional (`parceiros/` ↔ `database/`) cobrindo unicidade global de `uid` (todas as entidades de `database/`), distância Haversine `< 200 m` (convertendo E7 via `editor.core.coordenadas.e7_para_graus`), restrição `WeatherNext 3` e verificação/preenchimento SRTM via `ClienteTerrarium`.
- Compilar `generated/picos_parceiros.binarypb` de forma determinística e idempotente **sem tocar em `deploy()`** (mantendo o Editor Desktop e `agente_feedback` 100% isolados).
- Publicar e purgar `{versao_serving}/picos_parceiros.binarypb` em `serving/update_serving.py` migrando todas as URLs de `purge_manifests()` para constantes de `aresta_api.openapi.generated.python.serving`.
- Integrar validação leve de `parceiros/**` no CI (sem Qt/secrets, com SRTM ativo) e automação no `pr-integrator.yml` (incluindo promoções mistas `database/` + `parceiros/`).
- Alinhar `LICENCAS_RESUMO.md`, `README.md` e `tests/contrato_licenciamento_dinamico_test.py` à `PMA-0068`.

**Non-Goals:**
- Alterar qualquer módulo do Editor Desktop (`editor/`), `database/` existente, `indice.binarypb` ou `catalogo.db`.
- Cadastrar os picos reais do DaPraEscalar nesta PR inicial (esta Onda 2 entrega a infraestrutura + `generated/picos_parceiros.binarypb` vazio válido; os dados reais entram em PR dedicada de `parceiros/` usando o fluxo recém-criado).

## Decisions

### 1. Isolamento total de `deploy()` vs. compilação dedicada de parceiros (resolve B1)
- **Decisão:** `scripts/deploy_generated.py:deploy()` **não** lê, valida nem compila `parceiros/`. Em `passo_d_gerar_manifesto_serving()`, `"picos_parceiros.binarypb"` entra na lista `["indice.binarypb", "indice.yaml", "catalogo.db", "picos_parceiros.binarypb"]` **somente se o arquivo existir em `GENERATED_DIR`**.
- A compilação de `parceiros/` acontece exclusivamente por:
  1. `scripts/validador_picos_parceiros_lib.py` (`compilar_catalogo_picos_parceiros`, `atualizar_manifesto_serving_parceiros` e CLI `validar` / `compilar` / `preencher-altitudes`);
  2. Flag CLI dedicada `scripts/deploy_generated.py --apenas-parceiros` (que não chama `deploy()`, executa a validação estrutural/cruzada/geográfica completa sem SRTM de rede antes de serializar `picos_parceiros.binarypb` e atualiza `arquivos_serving.yaml`);
  3. No entrypoint CLI `if __name__ == "__main__"` de `scripts/deploy_generated.py`, quando executado em modo full rebuild sem `--target` (`target_paths is None`, ex.: `python scripts/deploy_generated.py --force`), executa explicitamente a compilação de `parceiros/` (emitindo aviso explícito se o diretório `parceiros/` não existir, nunca pulando em silêncio) e atualiza `arquivos_serving.yaml` — garantindo que `--force` no CLI do repo nunca perca `generated/picos_parceiros.binarypb`, sem afetar nenhum chamador Python de `deploy()`.
- **Alternativa rejeitada:** Chamar compilação de parceiros dentro de `deploy()` — quebraria o Editor Desktop (`workspace.py`, `croqui_experimental.py`) e `agente_feedback` ao salvar croquis.

### 2. Schema estrito, privacidade (`residencia_camera`) e licença ODbL 1.0 (resolve B7, B8, S4)
- **Decisão:** Cada `parceiros/<origem>.yaml` (nome de arquivo `^[a-z0-9][a-z0-9_-]*\.yaml$`) tem:
  - Cabeçalho obrigatório `# SPDX-License-Identifier: ODbL-1.0` + `# Copyright (C) YYYY Aresta Climb Contributors`, verificado centralmente por nova função `verificar_odbl_e_copyright_parceiros(raiz)` em `scripts/validador_cabecalhos.py` (chamada por `validar_todos_cabecalhos_e_licencas` e também na CLI do validador de parceiros). Quando `parceiros/` não possui arquivos `.yaml`, a checagem retorna lista vazia `[]` (sem erro).
  - Chaves raiz estritamente em `{"origem", "picos"}` (`picos` obrigatório, lista).
  - Chaves de item estritamente em `{"uid", "nome", "cidade", "estado", "pais_iso2", "latitude", "longitude", "altitude_m", "origem"}`. Qualquer chave extra (ex.: `tipo`, `privado`, `camera`) levanta `ErroValidacaoPicosParceiros`.
  - Bloqueio explícito (case-insensitive) do identificador `residencia_camera` no nome do arquivo, em `origem` ou em `nome` (Anexo §3.3).
- `parceiros/README.md` declara explicitamente que contribuições em `parceiros/*.yaml` licenciam os metadados factuais estruturados sob **ODbL 1.0** (`LICENSE.DATA`).

### 3. Validação cruzada bidirecional, E7 real e escopo global de UIDs (resolve B2, B3, S6)
- **Coleta de `database/`:** `carregar_referencias_database(database_dir)` percorre `database/*/croqui.yaml` (e os arquivos `*.md` / `mapa_navegacao` de cada croqui) para coletar:
  1. `uids_globais_database: dict[str, str]` — **todos** os UIDs (croqui, setores, grupos, escaladas, enfiadas, POIs, páginas, patrocinadores e navegação) mapeados para sua origem (`database/<slug>/...`), protegendo o espaço global `aresta.cc/<uid>` contra colisão;
  2. `croquis_com_coordenada: list[ReferenciaCroquiDatabase]` — extrai `localizacao.latitude` e `localizacao.longitude` (inteiros E7 em `croqui.yaml`) convertendo via **`editor.core.coordenadas.e7_para_graus`**, registrando `publicar_croqui: bool`.
- **Regras de distância (`< 200 m`, Haversine `R = 6_371_000.0 m`) e rascunhos:**
  - Croquis sem `localizacao` (ex.: 8 rascunhos atuais) são ignorados na distância sem erro.
  - Croquis publicados (`publicar_croqui: true`) a `< 200 m` de um pico parceiro → **erro bloqueante** (`ErroValidacaoPicosParceiros`), indicando o `croqui_uid` oficial para reutilização.
  - Croquis rascunho (`bool(dados.get("publicar_croqui", False)) == False`, isto é, chave ausente ou `false`, idêntico a `deploy_generated.py`) a `< 200 m` → **aviso não bloqueante** (mantido em `ResultadoValidacaoParceiros.avisos`), pois rascunhos ainda não entram em `v4/indice.binarypb`.
- **Sentido reverso (`serving/pr_db_validator.py` + `pr-db-validator.yml`):**
  - `pr-db-validator.yml` adiciona `parceiros` ao `sparse-checkout`.
  - `serving/pr_db_validator.py:validar_pull_request()` executa `validar_conflitos_croquis_com_parceiros(db_paths, raiz_repositorio / "parceiros")` antes de publicar a prévia, rejeitando (exit `10`) qualquer croqui novo/modificado cujo `uid` (ou subentidade) já exista em `parceiros/` ou que (quando `publicar_croqui: true` com `localizacao`) esteja a `< 200 m` de um pico em `parceiros/`. A mensagem explica o fluxo de promoção parceiro → oficial: manter o mesmo `uid` em `database/<slug>/croqui.yaml` e remover o registro de `parceiros/<origem>.yaml` na mesma PR.

### 4. Adaptador SRTM Terrarium e observabilidade de erros (resolve B4, S5)
- **Adaptador `AmostradorElevacaoTerrarium`:**
  - Recebe `cliente: ClienteTerrarium` por injeção (produção: `ClienteTerrarium()`; testes: `ClienteTerrariumFake()`) e mantém cache LRU limitado (`OrderedDict`, padrão `max_tiles_cache = 8`, retendo `<= 18 MB` de RAM independentemente do número de picos).
  - Em `validar_picos_parceiros`, todos os picos pendentes de verificação SRTM são agrupados por tile `(tx, ty)` antes da amostragem para garantir no máximo 1 download/decodificação por tile único mesmo em importações massivas (~2.000 picos).
  - Para cada tile ausente no cache, instancia `croqui_pb2.CaixaGeografica` pontual em E7 (`graus_para_e7`) e chama `cliente.baixar_grade_elevacao(envelope)`.
  - Se `parceiros/` não tiver picos, faz **zero** chamadas HTTP.
- **Execução no CI, escala SRTM e separação de exit codes / observabilidade:**
  - `validar` na CLI usa `--verificar-srtm` ativo por padrão (`tolerancia_srtm_m = 300.0`). Para evitar rebaixar tiles antigos a cada PR pequena no futuro, `validar_picos_parceiros` aceita `uids_para_srtm: set[str] | None = None` e a CLI aceita `--base-ref <ref>` (usado no `pr-parceiros-validator.yml` contra `origin/${{ github.base_ref }}`, com `timeout-minutes: 25` para suportar a importação inicial de ~2.000 picos ou lotes).
  - `compilar` e `--apenas-parceiros` executam integralmente a validação estrutural, cruzada e geográfica (sem consulta SRTM de rede) antes de serializar `picos_parceiros.binarypb`.
  - Regra estrita de exit codes: `ErroValidacaoPicosParceiros` → imprime relatório detalhado e retorna `CODIGO_SAIDA_RECUSA_VALIDACAO` (`10`, sentinela `[VALIDACAO_PR]`); **qualquer outra exceção** (ex.: `urllib.error.URLError`/`HTTPError`, `OSError` ou bug interno) → registra `logger.error` + imprime diagnóstico completo em `stderr` (com callback opcional `reportador_erro` injetável em `executar_cli`, sem acoplar `scripts/` a `editor/core/telemetria.py`), e retorna exit code `2` (sentinela `[ERRO_INTERNO_CI]` do GitHub Actions como canal oficial de observabilidade no CI).

### 5. Restrição territorial `WeatherNext 3` (fiel à PMA-0068 + confirmação S1)
- `PAISES_RESTRITOS_WN3 = frozenset({"JP", "KR", "ID", "CU", "IR", "KP", "SY", "RU", "BY"})`.
- Valida formato `^[A-Z]{2}$` em `pais_iso2`, rejeita qualquer país em `PAISES_RESTRITOS_WN3`, valida envoltória territorial brasileira (`lat [-34.5, 6.0]`, `lon [-74.5, -28.0]`) quando `pais_iso2 == "BR"`, e aplica caixas geográficas interiores conservadoras sem sobreposição externa para os territórios centrais dos países restritos.

### 6. Regra do Escoteiro em `serving/update_serving.py` (resolve B6)
- `serving/update_serving.py` importa `URL_SERVIDOR_PADRAO`, `ROTA_OBTER_INDICE_SERVING` e `ROTA_OBTER_CATALOGO_PICOS_PARCEIROS` de `aresta_api.openapi.generated.python.serving` (módulo Python puro, zero `google.protobuf`).
- Em `CloudflarePurger.purge_manifests(db_version)`: todas as 5 URLs purgadas são construídas a partir de `URL_SERVIDOR_PADRAO` (`indice.binarypb` via `ROTA_OBTER_INDICE_SERVING`, `picos_parceiros.binarypb` via `ROTA_OBTER_CATALOGO_PICOS_PARCEIROS`, e `indice.yaml`, `arquivos_serving.yaml`, `catalogo.db` via `{URL_SERVIDOR_PADRAO}/{db_version}/...`), eliminando todos os literais hardcoded de domínio.
- `"picos_parceiros.binarypb"` entra em `Deployer.MANIFESTOS_RAIZ` (3º estágio).

### 7. Workflows CI e `pr-integrator.yml` (resolve B2, S3)
- **`.github/workflows/pr-parceiros-validator.yml`**: disparado em `pull_request` com `paths: ['parceiros/**']`, `permissions: { contents: read }`, sem secrets/app-token, `uv sync --frozen --only-group deploy`, faz `git fetch --no-tags --depth=1 origin "$BASE_REF"` e roda `uv run python -m scripts.validador_picos_parceiros_lib validar --parceiros parceiros --database database --base-ref "origin/$BASE_REF"`, com sentinelas `[VALIDACAO_PR]` (exit `10`) e `[ERRO_INTERNO_CI]`; testado em novo `tests/workflow_pr_parceiros_validator_test.py`.
- **`.github/workflows/pr-code-validator.yml`**: adiciona `'parceiros/**'` em `paths-ignore` e `parceiros` em `sparse-checkout`.
- **`.github/workflows/pr-integrator.yml` + `serving/integrador_pr_lib.py`**:
  - Novo passo `changed-parceiros` (`arquivos-alterados --prefixo parceiros --profundidade-max 1`);
  - Novo passo `Executar Compilação de Picos Parceiros` rodando `PYTHONPATH=. uv run scripts/deploy_generated.py --apenas-parceiros` sempre que `steps.changed-parceiros.outputs.any_changed == 'true'` (funcionando tanto em PRs só de `parceiros/` quanto em PRs mistas de promoção parceiro → oficial!);
  - Em `realizar_merge_com_ressincronizacao` (`--parceiros-alterados`), caso ocorra conflito concorrente em `generated/`, recompila também `--apenas-parceiros` antes do commit/push!
  - `commitar_e_enviar_alteracoes` passa a fazer `git add generated/ database/` (e `parceiros/` não é mutado no integrador, apenas lido para gerar `generated/picos_parceiros.binarypb` e `generated/arquivos_serving.yaml`).

### 8. Normalização do spec `deploy-manifest-sync` (resolve B5)
- Antes de sincronizar/arquivar a change, normaliza `openspec/specs/deploy-manifest-sync/spec.md` de header legado `## ADDED Requirements` para `# deploy-manifest-sync Specification` / `## Purpose` / `## Requirements`, e o delta `MODIFIED` corrige `arquivos_serving.binarypb` → `arquivos_serving.yaml` incorporando `picos_parceiros.binarypb`.

## Matriz de Integração Transversal

| Ponto de Integração no Repositório | Impacto / Comportamento Esperado | Verificação / Justificativa |
| :--- | :--- | :--- |
| **Criação do zero (`parceiros/` vazio ou novo `<origem>.yaml`)** | `compilar_catalogo_picos_parceiros` gera `generated/picos_parceiros.binarypb` válido mesmo sem arquivos `.yaml`; `validador_cabecalhos` aceita `parceiros/` vazio e exige ODbL-1.0 assim que `.yaml` existir. | Testes em `validador_picos_parceiros_lib_test.py` e `validador_cabecalhos_test.py` + `generated/picos_parceiros.binarypb` inicial. |
| **Carregamento e validação cruzada `parceiros/` → `database/` (E7 real)** | Lê `database/*/croqui.yaml` convertendo `localizacao.{latitude,longitude}` via `e7_para_graus`; checa unicidade contra todos os UIDs de `database/` e distância `< 200 m` contra publicados (aviso para rascunhos, ignora sem `localizacao`). | Testes com fixtures E7 realistas + teste de integração lendo `database/` real do repo. |
| **Validação cruzada reversa `database/` → `parceiros/` e promoção parceiro → oficial** | `serving/pr_db_validator.py` + `pr-db-validator.yml` (sparse-checkout `parceiros`) rejeitam (exit `10`) colisão de UID ou `< 200 m` com `parceiros/`, aprovando quando o pico é removido de `parceiros/` e criado em `database/` com o mesmo `uid` na mesma PR. | Testes comportamentais em `serving/pr_db_validator_test.py`. |
| **Edição, adição, remoção e renomeação em `parceiros/`** | Mudanças em `parceiros/*.yaml` atualizam `picos_parceiros.binarypb` e seu SHA-256 em `arquivos_serving.yaml`; re-execução sem mudança preserva `gerado_em` e bytes idênticos. | Coberto em `validador_picos_parceiros_lib_test.py` e `deploy_generated_test.py`. |
| **Compilação em `scripts/deploy_generated.py` (isolamento do Editor Desktop e `agente_feedback`)** | `deploy()` **não** lê nem valida `parceiros/`; `passo_d_gerar_manifesto_serving` preserva `picos_parceiros.binarypb` quando existir; `--apenas-parceiros` (e CLI full rebuild sem `--target`) compila `picos_parceiros.binarypb` + atualiza `arquivos_serving.yaml`. | Coberto em `deploy_generated_test.py` (incluindo teste provando que `deploy()` sobre croqui não falha mesmo se `parceiros/` contiver arquivo inválido!). |
| **Publicação R2 e purga CDN (`serving/update_serving.py`)** | `picos_parceiros.binarypb` no 3º estágio (`MANIFESTOS_RAIZ`) e todas as 5 URLs de `purge_manifests()` via `aresta_api.openapi.generated.python.serving`, sem `google.protobuf`. | Coberto em `serving/update_serving_test.py` (subprocesso sem `google.protobuf` + `ClienteR2Fake` + HTTP loopback real). |
| **Integração automática de PR (`pr-integrator.yml` / `integrador_pr_lib.py`)** | PR só de `parceiros/` ou mista (`database/` + `parceiros/`) compila `--apenas-parceiros`, commita `generated/` com DCO `-s` e recompila parceiros em ressincronização de conflito. | Coberto em `serving/integrador_pr_lib_test.py` e `tests/workflow_pr_integrator_dco_test.py`. |
| **Workflows CI (`pr-parceiros-validator.yml`, `pr-db-validator.yml`, `pr-code-validator.yml`, `deploy.yml`)** | `pr-parceiros-validator.yml` roda com SRTM ativo sem Qt/secrets; `pr-db-validator.yml` inclui `parceiros`; `pr-code-validator.yml` ignora `parceiros/**` e faz sparse-checkout de `parceiros`; `deploy.yml` dispara via `generated/**`. | Coberto em `tests/workflow_pr_parceiros_validator_test.py` e `tests/workflow_pr_code_validator_test.py`. |
| **Contratos arquiteturais e privacidade (`governanca_testes`, `validador_cabecalhos`, `contrato_importacao_nanoid`, `fronteiras_contratos_aresta_api`, `esquema_proto`, `validador_cobertura`)** | Zero mocks, espelhamento 1:1, 100% linha+branch em código novo, `nanoid` exclusivo em `gerenciar_uids_lib.py`, cabeçalhos MPL-2.0/ODbL-1.0, `get_db_version() == VERSAO_SERVING_ATUAL`, proibição de `residencia_camera`. | Validado na suíte completa `pytest --cov --cov-branch` + `validador_cobertura` + `ruff` + `mypy`. |
| **Licenciamento e documentação (`LICENCAS_RESUMO.md`, `README.md`, `parceiros/README.md`)** | Remoção de `previsao.*`, documentação de `v2/consenso/*`, `sem_wn3`, `parceiros/` (ODbL 1.0), fluxo de deploy de parceiros e todas as 14 fontes meteorológicas. | Coberto em `tests/contrato_licenciamento_dinamico_test.py`. |
| **Editor Desktop Qt (`editor/`: UI, salvamento em background, diário, descarte, atalhos globais, recompilação experimental, teardown Qt, Robô Caótico, Smoke Test pós-build, Flatpak/MSIX)** | **N/A verificado:** nenhum arquivo em `editor/` é modificado, `deploy()` não lê nem valida `parceiros/`, e `parceiros/` fica fora do bundle do Editor. | Verificado pelo teste de isolamento de `deploy()` + suíte completa existente de Editor/Flatpak/MSIX. |
| **Jornada Ponta a Ponta (caminho real de produção)** | Teste E2E exercita o fluxo real: `parceiros/<origem>.yaml` (ODbL-1.0) + `database/` com `croqui.yaml` em E7 → validação + SRTM via `ClienteTerrariumFake` → `scripts/deploy_generated.py --apenas-parceiros` (gerando `picos_parceiros.binarypb` + `arquivos_serving.yaml`) → `Deployer.execute()` com `ClienteR2Fake` + servidor HTTP loopback de purga Cloudflare → leitura binária de `v4/picos_parceiros.binarypb` do R2 + verificação da purga CDN. | Implementado em `scripts/validador_picos_parceiros_lib_test.py`. |

## Risks / Trade-offs

- **[Risco] Instabilidade transitória do bucket público AWS Terrarium durante PRs de `parceiros/`** → Mitigação: filtro incremental `--base-ref` + cache de tiles por `(zoom, tx, ty)` minimizam requisições; falhas de rede/HTTP imprimem diagnóstico claro em `stderr` e encerram com exit code `2` (`[ERRO_INTERNO_CI]`, distinguível de recusa de dados `10`), permitindo retry transparente sem falso negativo e sem exigir secrets de Sentry em PRs de forks.
- **[Risco] Caixas geográficas interiores de países restritos não modelam fronteiras poligonais exatas** → Mitigação: combinação de `pais_iso2` obrigatório contra `PAISES_RESTRITOS_WN3`, envoltória `BR` e caixas interiores conservadoras sem falsos positivos em países vizinhos; fronteiras ambíguas são conferidas na revisão humana da PR.
- **[Risco] `pr-code-validator.yml` ignorando `parceiros/**`** → Mitigação: no GitHub Actions, `paths-ignore` só pula o job quando *todos* os arquivos alterados casam com `paths-ignore`; PRs mistas (código + `parceiros/`) executam ambos os validadores.
- **[Risco] Dependência do PR `aresta-climb/aresta_api#75`** → Mitigação: PR aberta em modo `--draft` apontando para o commit `85b609d`, com atualização do submódulo após merge de `aresta_api#75`.

## Migration Plan

1. Atualizar submódulo `aresta_api` para commit `85b609d` (PR `#75`).
2. Implementar biblioteca, extensões, workflows, normalização de spec, documentação e testes em TDD.
3. Gerar `generated/picos_parceiros.binarypb` inicial (catálogo vazio válido) e atualizar `generated/arquivos_serving.yaml`.
4. Após merge de `aresta_api#75` e desta PR na `main`, o `deploy.yml` publicará automaticamente `v4/picos_parceiros.binarypb` em `serving.arestaclimb.com` e purgará a CDN.
5. Rollback: reverter o commit remove `picos_parceiros.binarypb` do manifesto e o delta deploy do `update_serving.py` remove o objeto do R2.
