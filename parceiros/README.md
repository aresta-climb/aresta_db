# Catálogo de Picos Parceiros (`parceiros/`)

Este diretório armazena os cadastros declarativos de **picos públicos de escalada** mantidos por iniciativas parceiras da comunidade brasileira de escalada (como o [DaPraEscalar](https://dapraescalar.com.br/)) para receberem o consenso climático ONNX em `dinamico.arestaclimb.com` ([PMA-0068](../aresta_api/pmas/PMA-0068-consenso-climatico-onnx-shards-borda.md)).

## Isolamento Editorial

- Os arquivos em `parceiros/` permanecem **estritamente fora de `database/`**, **nunca** entram em `v4/indice.binarypb` nem em `catalogo.db` (SQLite do aplicativo) e **não** aparecem no Editor Aresta Desktop.
- Eles são compilados exclusivamente em `generated/picos_parceiros.binarypb` (`CatalogoPicosParceiros`) e publicados em `https://serving.arestaclimb.com/v4/picos_parceiros.binarypb`, consumido pelo pipeline meteorológico (`aresta_pipelines`).

## Licenciamento (ODbL 1.0)

Os metadados factuais estruturados em `parceiros/*.yaml` (identificador `uid`, nome, localização administrativa, coordenadas geográficas, altitude e origem) operam sob a **[Open Database License (ODbL 1.0)](../LICENSE.DATA)** — a mesma licença dos arquivos YAML de `database/`.

Ao abrir uma Pull Request adicionando ou atualizando arquivos em `parceiros/*.yaml` (com assinatura DCO `git commit -s`), você declara estar autorizado a conceder esses metadados estruturados sob **ODbL 1.0**. Todo arquivo `parceiros/<origem>.yaml` deve iniciar com:

```yaml
# SPDX-License-Identifier: ODbL-1.0
# Copyright (C) 2026 Aresta Climb Contributors
```

## Formato Estrito (`parceiros/<origem>.yaml`)

O nome do arquivo deve usar slug minúsculo (`^[a-z0-9][a-z0-9_-]*\.yaml$`, ex.: `parceiros/dapraescalar.yaml`). Subdiretórios e arquivos extras (como `.yml` ou `.txt`) são rejeitados explicitamente pelo validador (exceto este `README.md`). Apenas as chaves abaixo são aceitas (chaves desconhecidas como `tipo` ou campos privados são rejeitadas automaticamente):

```yaml
# SPDX-License-Identifier: ODbL-1.0
# Copyright (C) 2026 Aresta Climb Contributors
origem: dapraescalar
picos:
  - uid: V1StGXR80Z5jdH
    nome: Pedra do Baú
    cidade: São Bento do Sapucaí
    estado: SP
    pais_iso2: BR
    latitude: -22.6881
    longitude: -45.6594
    altitude_m: 1950.0
```

### Regras Validadas Automaticamente em CI

1. **Identificador universal (`uid`):** NanoID de exatamente **14 caracteres Base62** (`[0-9a-zA-Z]{14}`), único globalmente em `database/ ∪ parceiros/` (incluindo todos os UIDs de croquis, setores, grupos, escaladas, POIs, páginas, patrocinadores e navegação em `database/`).
2. **Proximidade com croquis oficiais (`>= 200 m`):** picos a menos de `200 m` (distância Haversine) de um croqui publicado em `database/` (`publicar_croqui: true`) são recusados — reutilize diretamente o `croqui_uid` oficial de `v4/indice.binarypb` na tabela de mapeamento do parceiro. Croquis em rascunho (`publicar_croqui` ausente/`false`) emitem apenas aviso.
3. **Privacidade estrita:** registros privados ou referências a `residencia_camera` são terminantemente proibidos em `parceiros/` e `picos_parceiros.binarypb`.
4. **Conformidade territorial (`WeatherNext 3`):** códigos `pais_iso2` e coordenadas em países restritos (`JP`, `KR`, `ID`, `CU`, `IR`, `KP`, `SY`, `RU`, `BY`) são bloqueados automaticamente; registros com `pais_iso2: BR` devem cair dentro da envoltória territorial do Brasil.
5. **Altitude física e relevo SRTM:** `altitude_m` é obrigatório, numérico finito entre `-500 m` e `9.000 m`, e verificado contra o relevo SRTM AWS Terrarium (`z=14`, tolerância `300 m`) com agrupamento por tile e cache LRU limitado (`<= 18 MB` RAM) para todos os picos novos ou alterados na Pull Request. Para importações iniciais grandes (> 500 picos novos de uma vez), recomenda-se enviar em lotes ou contar com a janela de `25 min` do workflow de validação.

## Preenchimento Automático de Altitude SRTM e Validação Local

```bash
# Preencher altitudes ausentes em um arquivo usando relevo SRTM (AWS Terrarium z=14)
uv run python -m scripts.validador_picos_parceiros_lib preencher-altitudes parceiros/dapraescalar.yaml

# Validar integralmente (schema, SPDX ODbL-1.0, UIDs, distância < 200 m, WN3 e SRTM)
uv run python -m scripts.validador_picos_parceiros_lib validar --parceiros parceiros --database database
```

## Promoção de Pico Parceiro para Croqui Oficial (`parceiros/` → `database/`)

Quando um pico cadastrado em `parceiros/<origem>.yaml` ganhar um croqui completo no Aresta:

1. Crie o croqui em `database/<slug>/croqui.yaml` preservando exatamente o **mesmo `uid`** que o pico já tinha em `parceiros/<origem>.yaml`.
2. Remova a entrada correspondente de `parceiros/<origem>.yaml` **na mesma Pull Request**.
3. O integrador recompilará o croqui e `generated/picos_parceiros.binarypb` juntos, mantendo continuidade total de histórico climático e links `aresta.cc/<uid>` sem quebrar nenhum parceiro.
