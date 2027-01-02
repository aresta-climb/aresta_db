# Proposta — Catálogo de Picos Parceiros e Publicação no Serving (`PMA-0068`)

> **Governança PMA:** Implementa a Onda 2 da **[PMA-0068](../../../aresta_api/pmas/PMA-0068-consenso-climatico-onnx-shards-borda.md)** aprovada e integrada na `main` do `aresta_api` (especificação técnica em [PMA-0068-anexo-tecnico.md](../../../aresta_api/pmas/anexos/PMA-0068-anexo-tecnico.md)), consumindo os contratos gerados em `aresta-climb/aresta_api#75`.
> **Decisões complementares confirmadas pelo mantenedor (2027-01-02):** (1) metadados estruturados em `parceiros/*.yaml` operam sob **ODbL 1.0** com cabeçalho SPDX obrigatório (coerente com `database/` e `LICENSE.DATA`), permitindo promoção direta de um pico parceiro para `database/`; (2) escopo geográfico fiel à `PMA-0068` (qualquer país permitido exceto os 9 restritos pela licença do `WeatherNext 3`).

## Why

O ecossistema Aresta precisa escalar o consenso climático ONNX (`dinamico.arestaclimb.com`) de ~32 croquis oficiais para ~2.000 pontos públicos de escalada, incorporando catálogos parceiros (como `dapraescalar.com.br`) sem poluir a base editorial de croquis em `database/` nem inflar o índice mobile (`v4/indice.binarypb`) ou o catálogo SQLite (`catalogo.db`). Além disso, com o corte limpo das previsões legadas (`v1/picos/{pico_id}/previsao.*`) na PMA-0068, a documentação legal do repositório (`LICENCAS_RESUMO.md` e `README.md`) precisa refletir o novo modelo `v2/consenso/*` e todas as 14 fontes meteorológicas.

## What Changes

- **Novo diretório `parceiros/` fora de `database/`**: armazena arquivos declarativos `parceiros/<origem>.yaml` sob licença **ODbL 1.0** (com `parceiros/README.md` explicando schema, concessão ODbL 1.0 e fluxo de promoção parceiro → oficial) listando picos públicos parceiros identificados pelo NanoID canônico de 14 caracteres Base62 (`uid`), totalmente isolados de `indice.binarypb` e `catalogo.db`.
- **Nova biblioteca de validação e compilação (`scripts/validador_picos_parceiros_lib.py`)**:
  - Aplica schema YAML estrito (rejeitando chaves desconhecidas como `tipo` e proibindo registros `residencia_camera` conforme Anexo §3.3).
  - Valida formato NanoID 14c Base62 via `scripts.gerenciar_uids_lib.validar_uid` (respeitando o encapsulamento exclusivo de `nanoid`).
  - Garante unicidade global de `uid` contra **todos** os UIDs de `database/` (croquis, setores, grupos, escaladas, POIs, páginas, patrocinadores e navegação) e contra `parceiros/`.
  - Converte coordenadas E7 (`editor.core.coordenadas.e7_para_graus`) dos croquis em `database/*/croqui.yaml` e rejeita qualquer pico parceiro a menos de `200 m` (Haversine) de um croqui publicado (`publicar_croqui: true`), emitindo aviso sem bloqueio para rascunhos (`publicar_croqui` ausente/`false`) e ignorando rascunhos sem `localizacao`.
  - Rejeita países restritos pela licença do Google DeepMind `WeatherNext 3` (`JP`, `KR`, `ID`, `CU`, `IR`, `KP`, `SY`, `RU`, `BY`), verificando tanto `pais_iso2` quanto coerência territorial do Brasil (`BR`) e caixas geográficas interiores conservadoras.
  - Valida faixa física de `altitude_m` (`-500 m` a `9.000 m`), consulta o relevo SRTM via `AmostradorElevacaoTerrarium` (adaptador com cache de tiles sobre `geoespacial.cliente_terrarium.ClienteTerrarium`, ativo por padrão no validador de CI com tolerância `300 m` e otimizado para consultar SRTM apenas dos picos novos/alterados contra a branch base em PRs) e oferece subcomando de preenchimento automático de altitudes SRTM.
  - Separa exceções tipadas de dados (`ErroValidacaoPicosParceiros`, exit `10`) de quaisquer outras falhas de rede/HTTP/infra (diagnóstico estruturado em `stderr` + exit `2` `[ERRO_INTERNO_CI]`, com `reportar_erro(..., etapa="validador_picos_parceiros")` apenas para exceção inesperada local quando o SDK estiver instalado).
  - Compila deterministicamente `generated/picos_parceiros.binarypb` (`CatalogoPicosParceiros` ordenado por `uid`), preservando idempotência binária (`gerado_em` inalterado) quando o conjunto de picos não muda.
- **Extensão de `scripts/validador_cabecalhos.py`**: centraliza a verificação de cabeçalho `# SPDX-License-Identifier: ODbL-1.0` + Copyright para arquivos `parceiros/*.yaml` (quando existirem).
- **Validação cruzada bidirecional em `serving/pr_db_validator.py`**: PRs que alteram `database/**` passam a verificar colisões de `uid` e proximidade `< 200 m` contra `parceiros/`, orientando o fluxo de promoção parceiro → oficial na mesma PR.
- **Integração desacoplada com compilador e serving R2 (sem impactar o Editor Desktop)**:
  - `deploy()` em `scripts/deploy_generated.py` **não** varre `parceiros/` (preservando 100% o Editor Desktop e `agente_feedback`); `passo_d_gerar_manifesto_serving()` preserva `picos_parceiros.binarypb` quando já presente em `GENERATED_DIR`.
  - Nova flag CLI `scripts/deploy_generated.py --apenas-parceiros` (e recomposição no entrypoint CLI full rebuild) compila `generated/picos_parceiros.binarypb` e atualiza `generated/arquivos_serving.yaml`.
  - `serving/update_serving.py` inclui `"picos_parceiros.binarypb"` em `Deployer.MANIFESTOS_RAIZ` (3º estágio) e migra integralmente `CloudflarePurger.purge_manifests()` para usar `URL_SERVIDOR_PADRAO`, `ROTA_OBTER_INDICE_SERVING` e `ROTA_OBTER_CATALOGO_PICOS_PARCEIROS` de `aresta_api.openapi.generated.python.serving` (sem importar `google.protobuf`).
  - Novo teste Fail-Fast em `tests/esquema_proto_test.py` garante sincronia `get_db_version() == VERSAO_SERVING_ATUAL` e esquema de `picos_parceiros_pb2`.
- **Workflows leves para PRs de parceiros (`.github/workflows/`)**:
  - Cria `.github/workflows/pr-parceiros-validator.yml` (`paths: ['parceiros/**']`, `permissions: { contents: read }`, sem Qt/secrets, validação com SRTM ativo, sentinelas `[VALIDACAO_PR]` exit `10` e `[ERRO_INTERNO_CI]`).
  - Ajusta `pr-db-validator.yml` (`sparse-checkout` inclui `parceiros`), `pr-code-validator.yml` (`paths-ignore` + `sparse-checkout` de `parceiros`) e `pr-integrator.yml` (`changed-parceiros` + compilação leve `--apenas-parceiros` inclusive em promoções mistas e ressincronizações).
- **Atualização da documentação legal e do repositório (**BREAKING** documental em relação a `previsao.*`)**:
  - Atualiza `LICENCAS_RESUMO.md`, `README.md` e `tests/contrato_licenciamento_dinamico_test.py` removendo `v1/picos/{pico_id}/previsao.*` e documentando `v2/consenso/*`, espelhos `sem_wn3`, `parceiros/` sob ODbL 1.0, pipeline `picos_parceiros.binarypb` e todas as 14 fontes meteorológicas.
- **Artefato inicial gerado**: gera `generated/picos_parceiros.binarypb` inicial (catálogo vazio válido) e registra seu SHA-256 em `generated/arquivos_serving.yaml`.

## Capabilities

### New Capabilities
- `picos-parceiros-serving`: Cadastro declarativo ODbL 1.0 em `parceiros/`, validação cruzada bidirecional (UID, E7 `< 200 m`, licença WN3, privacidade `residencia_camera`, SRTM via Terrarium), compilação determinística de `picos_parceiros.binarypb` e validação leve em CI.

### Modified Capabilities
- `deploy-manifest-sync`: Normaliza o spec para refletir `arquivos_serving.yaml`, inclui `picos_parceiros.binarypb` no manifesto, no 3º estágio de upload para Cloudflare R2 e na purga de cache CDN via constantes de `aresta_api`, e impõe contrato Fail-Fast com `VERSAO_SERVING_ATUAL`.
- `plain-language-legal`: Atualiza a delimitação legal do serviço dinâmico (`LICENCAS_RESUMO.md` e `README.md`) removendo a camada legada `previsao.*` e documentando `v2/consenso/*`, espelhos `sem_wn3`, `parceiros/` (ODbL 1.0) e todas as 14 fontes meteorológicas.

## Impact

- **Submódulo:** `aresta_api` atualizado para o commit `85b609d` da PR `#75`.
- **Código Python:** `scripts/validador_picos_parceiros_lib.py` (+ `_test.py`), `scripts/validador_cabecalhos.py` (+ `_test.py`), `scripts/deploy_generated.py` (+ `_test.py`), `serving/pr_db_validator.py` (+ `_test.py`), `serving/update_serving.py` (+ `_test.py`), `serving/integrador_pr_lib.py` (+ `_test.py`).
- **Dados e artefatos:** `parceiros/README.md`, `generated/picos_parceiros.binarypb`, `generated/arquivos_serving.yaml`.
- **Workflows e contratos:** `.github/workflows/{pr-parceiros-validator,pr-db-validator,pr-code-validator,pr-integrator}.yml`, `LICENCAS_RESUMO.md`, `README.md`, `tests/{contrato_licenciamento_dinamico_test,workflow_pr_code_validator_test,workflow_pr_parceiros_validator_test,workflow_pr_integrator_dco_test,esquema_proto_test}.py`.
- **Fora de escopo:** Editor Desktop Qt (`editor/`), `database/` existente e `catalogo.db` não são alterados.
