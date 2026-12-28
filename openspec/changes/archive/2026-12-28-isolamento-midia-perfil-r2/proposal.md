# Proposal

## Why

A **PMA-0057** aprovada na `main` do `aresta_api` isola as fotos de perfil dos escaladores no bucket Cloudflare R2 dedicado `aresta-perfil` (`https://perfil.arestaclimb.com/{autor_id_publico}/avatar.webp?v={sha256}`), eliminando o acoplamento com `serving.arestaclimb.com/perfil/`. O Editor Desktop (`aresta_db`) precisa atualizar seu submódulo `aresta_api` e alinhar `ClienteAuthSupabase` para validar URLs de avatar contra `self.url_midia_perfil` (suportando tanto `https://perfil.arestaclimb.com` em produção quanto servidores loopback em testes) sem manter nenhum fallback legado.

## What Changes

- **Submódulo `aresta_api`**: atualiza o ponteiro para o commit `f1d68d5` (`aresta-climb/aresta_api#67`), trazendo `URL_CDN_MIDIA_PERFIL`, `URL_SERVIDOR_PADRAO = "https://perfil.arestaclimb.com"`, chaves de 2 segmentos e `extrair_endereco_midia_perfil_de_url(url, base_url=...)`.
- **BREAKING — `editor/core/cliente_auth_supabase.py`**: passa explicitamente `base_url=self.url_midia_perfil` em `extrair_endereco_midia_perfil_de_url(avatar_url_atual.strip(), base_url=self.url_midia_perfil)` e exige posse `endereco.autor_id_publico == autor_id` ao preservar `avatar_url_atual`, rejeitando URLs externas OAuth, de terceiros ou do domínio legado `serving.arestaclimb.com/perfil/`.
- **Paridade no dublê `editor/core/cliente_auth_supabase_fake.py`**: expõe `self.url_midia_perfil` (padrão `URL_SERVIDOR_MIDIA_PADRAO.rstrip("/")`, configurável no `__init__` e repassado a `construir_url_publica_midia_perfil`) e valida `avatar_url_atual` em `salvar_perfil_publico` com `extrair_endereco_midia_perfil_de_url(..., base_url=self.url_midia_perfil)` e posse `autor_id`, garantindo paridade estrita com o cliente real.
- **Guarda arquitetural AST (`tests/fronteiras_contratos_aresta_api_test.py`)**: adiciona `"perfil.arestaclimb.com"` e `"serving.arestaclimb.com/perfil/"` em `TRECHOS_ROTAS_E_HOSTS_PROIBIDOS` para impedir qualquer literal hardcoded fora de `aresta_api/`.
- **Testes unitários e de integração**: atualiza `editor/core/cliente_auth_supabase_test.py`, `editor/core/cliente_auth_supabase_fake_test.py`, `editor/views/dialogos/dialogo_perfil_autor_test.py` e `tests/fronteiras_contratos_aresta_api_test.py` com cobertura linha+branch 100%.

## Capabilities

### New Capabilities
- `isolamento-midia-perfil-r2`: Consumo canônico pelo Editor Desktop dos contratos `identidade_perfil` e `midia_perfil` da PMA-0057 sob `https://perfil.arestaclimb.com` com validação estrita de origem contra `self.url_midia_perfil`.

### Modified Capabilities
<!-- Nenhuma capability existente em openspec/specs/ sofre alteração de requisitos. -->

## Impact

- **Governança**: Implementa a **PMA-0057** aprovada na `main` de `aresta_api` (dependente do merge de `aresta-climb/aresta_api#67`).
- **Escopo**: `aresta_api` (submódulo), `editor/core/cliente_auth_supabase.py`, testes de autenticação e diálogo de perfil. Nenhum impacto em `database/`, compilador de croquis ou formato `.binarypb`.
