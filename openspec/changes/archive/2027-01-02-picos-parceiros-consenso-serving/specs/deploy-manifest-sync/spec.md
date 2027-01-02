## MODIFIED Requirements

### Requirement: Manifesto Compilation
The system SHALL compute the sha256 checksum of every file residing in the `generated/` directory after a successful build (including `picos_parceiros.binarypb` when present) and store it in `arquivos_serving.yaml`.

#### Scenario: Database build is successful
- **WHEN** the `deploy_generated.py` script finishes compiling croquis or partner peaks (`--apenas-parceiros`)
- **THEN** it generates or updates `arquivos_serving.yaml` containing the relative path and sha256 checksum for all generated assets, including `picos_parceiros.binarypb`.

## ADDED Requirements

### Requirement: Publicação e Purga de Picos Parceiros no Serving
O sistema MUST enviar `picos_parceiros.binarypb` no 3º estágio de manifestos raiz para o Cloudflare R2 e incluí-lo na purga de cache CDN do Cloudflare junto aos demais manifestos raiz, utilizando exclusivamente as constantes canônicas de URL e rota de `aresta_api.openapi.generated.python.serving` sem importar `google.protobuf`.

#### Scenario: Upload em estágio final e purga de cache de picos_parceiros.binarypb
- **WHEN** `serving/update_serving.py` executa full deploy ou delta deploy com `picos_parceiros.binarypb` presente no manifesto
- **THEN** `picos_parceiros.binarypb` é enviado no 3º estágio para `{db_version}/picos_parceiros.binarypb` e todas as URLs de manifestos raiz (incluindo `picos_parceiros.binarypb`) são montadas a partir de `aresta_api.openapi.generated.python.serving` na requisição de purga do Cloudflare.

#### Scenario: Execução de update_serving sem google.protobuf
- **WHEN** `serving/update_serving.py` é importado em ambiente Python enxuto sem `google.protobuf`
- **THEN** o módulo importa normalmente `aresta_api.openapi.generated.python.serving` e executa sem erro de importação.

### Requirement: Sincronia Fail-Fast de Versão de Serving com aresta_api
O sistema MUST manter a versão de serving calculada por `get_db_version()` estritamente sincronizada com `VERSAO_SERVING_ATUAL` publicada em `aresta_api`, falhando na suíte de testes de contrato caso haja divergência.

#### Scenario: Detecção de divergência entre migrações e aresta_api
- **WHEN** a suíte de testes de contrato é executada
- **THEN** ela verifica que `get_db_version()` é exatamente igual a `aresta_api.openapi.generated.python.versao_serving.VERSAO_SERVING_ATUAL`.
