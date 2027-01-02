# deploy-manifest-sync Specification

## Purpose
Controla a compilação do manifesto de arquivos servidos (`arquivos_serving.yaml`) e o deploy incremental/completo para o Cloudflare R2 com purga de cache CDN.

## Requirements

### Requirement: Manifesto Compilation
The system SHALL compute the sha256 checksum of every file residing in the `generated/` directory after a successful build (including `picos_parceiros.binarypb` when present) and store it in `arquivos_serving.yaml`.

#### Scenario: Database build is successful
- **WHEN** the `deploy_generated.py` script finishes compiling croquis or partner peaks (`--apenas-parceiros`)
- **THEN** it generates or updates `arquivos_serving.yaml` containing the relative path and sha256 checksum for all generated assets, including `picos_parceiros.binarypb`.

### Requirement: Full Deploy Fallback
The system SHALL execute a full download of git blobs and perform a bulk upload to Cloudflare R2 when the remote manifest is missing.

#### Scenario: Remote manifest is absent
- **WHEN** the deployment script attempts to fetch `vX/arquivos_serving.binarypb` from R2 and fails
- **THEN** it executes `git checkout HEAD -- generated/` to fetch all blobs, and uploads every file within `generated/` to the R2 bucket.

### Requirement: Delta Deploy Optimization
The system SHALL parse the remote and local manifests to detect differences and execute partial blobless checkouts and partial uploads to R2.

#### Scenario: Files are added or modified
- **WHEN** the deployment script detects new or changed checksums in the local manifest compared to the remote manifest
- **THEN** it checks out exclusively those specific files from git and uploads them to the R2 bucket.

#### Scenario: Files are deleted
- **WHEN** the deployment script detects files present in the remote manifest that are absent in the local manifest
- **THEN** it executes a delete operation against the Cloudflare R2 API for those specific paths.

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
