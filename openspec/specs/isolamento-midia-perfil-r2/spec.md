# isolamento-midia-perfil-r2 Specification

## Purpose

Define o consumo canônico pelo Editor Desktop (`aresta_db`) dos contratos da **PMA-0057** para envio, remoção e validação de fotos de perfil no domínio dedicado `https://perfil.arestaclimb.com`, sem prefixo legado `/perfil/` e com validação estrita da origem configurada em `ClienteAuthSupabase`.

## Requirements

### Requirement: Consumo canônico do host `perfil.arestaclimb.com` e validação estrita contra `url_midia_perfil`
O `ClienteAuthSupabase` e o dublê `ClienteAuthSupabaseFake` SHALL utilizar `URL_SERVIDOR_PADRAO` de `aresta_api/openapi/generated/python/midia_perfil.py` (`https://perfil.arestaclimb.com`) como origem padrão de mídia (`self.url_midia_perfil`) e SHALL validar `avatar_url_atual` via `extrair_endereco_midia_perfil_de_url(url, base_url=self.url_midia_perfil)` exigindo também posse `endereco.autor_id_publico == autor_id` antes de preservar a URL existente.

#### Scenario: Avatar canônico do próprio autor na origem configurada é preservado sem novo upload
- **WHEN** `salvar_perfil_publico` recebe `avatar_url_atual` pertencente à origem configurada em `self.url_midia_perfil` e ao mesmo `autor_id_publico` no formato `{base_url}/{autor_id_publico}/avatar.webp?v={sha256}` (produção `https://perfil.arestaclimb.com` ou servidor HTTP loopback local)
- **THEN** o cliente e o dublê SHALL preservar a URL diretamente em `public.perfis` sem executar novo download ou `PUT` no R2

#### Scenario: URL legada `serving.arestaclimb.com/perfil/`, de outro autor ou externa OAuth não é aceita como canônica
- **WHEN** `salvar_perfil_publico` recebe `avatar_url_atual` apontando para provedor OAuth externo, para `https://serving.arestaclimb.com/perfil/{autor_id}/avatar.webp`, para origem divergente ou para `autor_id_publico` de outro escalador
- **THEN** `ClienteAuthSupabase` SHALL não preservá-la como canônica (reimportando quando houver origem alcançável ou gravando `None`), e `ClienteAuthSupabaseFake` SHALL gravar `None` quando `bytes_avatar_webp` não for fornecido

### Requirement: Guarda arquitetural AST contra hardcoding de `perfil.arestaclimb.com` e caminho legado
O teste de fronteiras `tests/fronteiras_contratos_aresta_api_test.py` SHALL proibir literais hardcoded `"perfil.arestaclimb.com"` e `"serving.arestaclimb.com/perfil/"` em todo código Python de produção fora de `aresta_api/`.

#### Scenario: Literal hardcoded de host de perfil em código de produção é barrado pela inspeção AST
- **WHEN** `inspecionar_literais_contrato_hardcoded` analisa módulo Python contendo `"https://perfil.arestaclimb.com/..."` ou `"https://serving.arestaclimb.com/perfil/..."` fora de docstrings
- **THEN** a inspeção AST SHALL reportar violação exigindo importação dos contratos gerados em `aresta_api.openapi.generated.python`
