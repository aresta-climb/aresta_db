# Design

## Context

Veja `proposal.md` para o contexto da **PMA-0057**. Com o submódulo `aresta_api` atualizado para `f1d68d5`, `URL_SERVIDOR_MIDIA_PADRAO` já resolve para `https://perfil.arestaclimb.com`, `construir_url_publica_midia_perfil` emite URLs sem `/perfil/` e `extrair_endereco_midia_perfil_de_url(url, base_url=...)` passou a validar estritamente a origem `(scheme, host, porta efetiva)`.

## Goals / Non-Goals

**Goals:**
- Garantir que `ClienteAuthSupabase.salvar_perfil_publico` passe `base_url=self.url_midia_perfil` para `extrair_endereco_midia_perfil_de_url`, preservando o funcionamento contra servidores HTTP loopback locais e rejeitando hosts externos/legados.
- Manter 100% de cobertura, zero mocks internos, Ruff/Mypy/Pytest verdes e zero referências legadas em `editor/`.

**Non-Goals:**
- Não altera a UI do `DialogoPerfilAutor`, o fluxo de conversão WebP nem pipelines de compilação de `database/`.

## Decisions

- **Repasse explícito de `base_url=self.url_midia_perfil` e posse de `autor_id` em `editor/core/cliente_auth_supabase.py`**: evita quebra quando `ARESTA_MIDIA_PERFIL_URL` ou o modo loopback de testes (`http://127.0.0.1:<porta>`) sobrescrevem o servidor de mídia, impede preservar URL de outro `autor_id_publico` e mantém corte limpo em produção (`https://perfil.arestaclimb.com`).
- **Paridade completa no `ClienteAuthSupabaseFake` (`editor/core/cliente_auth_supabase_fake.py`)**: expõe `self.url_midia_perfil` (padrão `URL_SERVIDOR_MIDIA_PADRAO.rstrip("/")`, configurável no `__init__` e repassado a `construir_url_publica_midia_perfil`) e aplica a mesma regra de preservação estrita (`extrair_endereco_midia_perfil_de_url(..., base_url=self.url_midia_perfil)` + posse `autor_id`) em `salvar_perfil_publico`, gravando `None` para URLs legadas/OAuth/terceiros quando `bytes_avatar_webp is None`.
- **Guarda AST estendida (`tests/fronteiras_contratos_aresta_api_test.py`)**: inclui `"perfil.arestaclimb.com"` e `"serving.arestaclimb.com/perfil/"` em `TRECHOS_ROTAS_E_HOSTS_PROIBIDOS` para blindar o Princípio XII contra regressões.
- **Isolamento de rede nos testes (`tests/bloqueador_rede.py`)**: como `conftest.py` bloqueia DNS externo no `pytest`, a jornada HTTP de rejeição + reimportação em `cliente_auth_supabase_test.py` exercita (a) caminho legado de 3 segmentos no próprio loopback (`{url_base}/perfil/{autor_id}/avatar.webp`), (b) segundo `ServidorHttpCoreFake` em outra porta loopback (origem divergente), (c) URL de outro `autor_id_publico` na mesma origem e (d) literal `"https://serving.arestaclimb.com/perfil/..."` com `bytes_avatar_webp != None` (verificando `avatar_url: None` no 1º upsert) + cobertura direta no `ClienteAuthSupabaseFake`.

## Matriz de Integração Transversal

| Ponto de Integração no Repositório | Estado Atual | Ação Obrigatória neste PR |
| :--- | :--- | :--- |
| `aresta_api` (submódulo) | Aponta para `63bcad0` | Atualizar para `f1d68d5` (PR #67) |
| `editor/core/cliente_auth_supabase.py` | Chama `extrair_endereco_midia_perfil_de_url(avatar_url_atual.strip())` sem `base_url` nem posse `autor_id`; docstring cita `perfil/{autor_id}/*` | Passar `base_url=self.url_midia_perfil`, exigir `endereco.autor_id_publico == autor_id` e atualizar docstring |
| `editor/core/cliente_auth_supabase_fake.py` | Não expõe `url_midia_perfil` e grava `avatar_url_atual` bruto (aceitando URL legada/OAuth) | Expor `url_midia_perfil`, passar `base_url=self.url_midia_perfil` em `construir_url_publica_midia_perfil` e validar `avatar_url_atual` com `extrair_endereco_midia_perfil_de_url` + posse `autor_id` |
| `tests/fronteiras_contratos_aresta_api_test.py` | Não inclui `perfil.arestaclimb.com` nem `serving.arestaclimb.com/perfil/` em `TRECHOS_ROTAS_E_HOSTS_PROIBIDOS` | Adicionar ambos os trechos proibidos e cobrir na inspeção AST |
| `editor/core/cliente_auth_supabase_test.py` e `_fake_test.py` | Esperam `https://serving.arestaclimb.com/perfil/...` | Atualizar para `https://perfil.arestaclimb.com/...` e cobrir preservação loopback, posse `autor_id`, origem divergente e rejeição/reimportação de URL legada sem tocar DNS externo |
| `editor/views/dialogos/dialogo_perfil_autor_test.py` e `editor/views/tela_de_abertura_test.py` | Fixtures usam `serving.arestaclimb.com/perfil/...` ou `ClienteAuthSupabaseFake` com URL OAuth externa | Atualizar fixture do diálogo para `perfil.arestaclimb.com` e executar `tela_de_abertura_test.py` + `integracao_auth_supabase_test.py` para confirmar zero regressões |
| Criação/carregamento/edição/renomeação/exclusão/diário/compilação de croquis | Não acoplados à URL de avatar | **Inalterado** (`N/A` — `database/` e compilador não consomem `midia_perfil`) |
| Robô Caótico (`editor/caos/`) e Smoke Test pós-build (`smoke_test_pacote.py`) | Não executam upload autenticado real em nuvem | `N/A` justificado: nenhuma alteração de UI, compilador, persistência de croqui ou artefatos de pacote; jornada E2E coberta por `cliente_auth_supabase_test.py` contra micro-servidor HTTP local real |

## Risks / Trade-offs

- **[Versão em desenvolvimento com URL antiga]** → Como perfis ainda não foram lançados em produção, o corte limpo sem dual-read alinha o Editor imediatamente ao novo domínio após o merge da `aresta_api#67` e do backend.
