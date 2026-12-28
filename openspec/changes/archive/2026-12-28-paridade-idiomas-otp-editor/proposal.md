# Proposta: Paridade Canônica de Idiomas e `data.idioma_preferido` no Login OTP do Editor (`PMA-0055` — PR 4)

## Governança PMA
- **PMA aprovada**: `PMA-0055` (`aresta_api/pmas/PMA-0055-internacionalizacao-web-emails-lojas-ecossistema.md` + `aresta_api/pmas/anexos/PMA-0055-anexo-tecnico.md`, seção 6 — Fatia PR 4).
- **Dependência de contrato**: `aresta-climb/aresta_api#66` (expansão de `CATALOGO_IDIOMAS_OFICIAIS_ARESTA` em `aresta_api/openapi/generated/python/idiomas_oficiais.py` e adição de `data: DadosOtpEmailAuth` em `RequisicaoOtpEmailAuth` em `aresta_api/openapi/generated/python/perfil.py`).

## Por quê
1. **Fonte única de verdade de idiomas (`AGENTS.md` Princípio XII)**: atualmente `editor/core/traducoes_croqui.py` mantém literais duplicados para `IDIOMAS_SUPORTADOS`, `NOMES_AUTONIMOS_IDIOMAS` e `IDIOMA_ORIGINAL_PADRAO`, além de checagens literais `idioma.split("-")[0] == "ar"` nas views de tradução (`botao_traducoes_inline.py`, `widget_editor_traducoes.py`). Com `CATALOGO_IDIOMAS_OFICIAIS_ARESTA` expandido em `aresta_api`, o módulo deve derivar 100% desses metadados diretamente do contrato canônico, com teste automatizado de paridade para impedir deriva futura.
2. **E-mails OTP localizados via Send Email Hook (`PMA-0055` §5)**: no primeiro login por e-mail via `POST /auth/v1/otp`, o usuário ainda não existe em `public.perfis`. O `ClienteAuthSupabase.solicitar_codigo_otp` precisa enviar `"data": {"idioma_preferido": "pt-BR"}` (tipado via `RequisicaoOtpEmailAuth`/`DadosOtpEmailAuth` de `aresta_api` e derivado do catálogo canônico) para que a Edge Function `enviar-email-auth` entregue o e-mail OTP no idioma correto do Editor Desktop (`pt-BR`) sem depender de heurística nem alterar `public.perfis.idioma_preferido` (`"pt"`).

## O que muda
1. Atualizar `editor/core/traducoes_croqui.py` para derivar `IDIOMAS_SUPORTADOS`, `IDIOMAS_SUPORTADOS_SET`, `NOMES_AUTONIMOS_IDIOMAS`, `IDIOMA_ORIGINAL_PADRAO` e o helper `idioma_eh_rtl(idioma: str) -> bool` diretamente de `aresta_api.openapi.generated.python.idiomas_oficiais.CATALOGO_IDIOMAS_OFICIAIS_ARESTA`.
2. Atualizar `editor/views/componentes/botao_traducoes_inline.py`, `editor/views/widget_editor_traducoes.py` e `serving/renderizador_resumo_pr_lib.py` para reutilizar `idioma_eh_rtl(...)` (preservando suporte adicional a `he`/`fa`/`ur` no renderizador de resumo de PR).
3. Atualizar `editor/core/cliente_auth_supabase.py` (`ClienteAuthSupabase.solicitar_codigo_otp`) para incluir `"data": {"idioma_preferido": IDIOMA_OTP_EDITOR_BCP47}` (`"pt-BR"`, derivado de `CATALOGO_IDIOMAS_OFICIAIS_ARESTA` para `IDIOMA_PREFERIDO_EDITOR`), preservando integralmente `IDIOMA_PREFERIDO_EDITOR = "pt"` para `public.perfis`.
4. Atualizar `editor/core/cliente_auth_supabase_fake.py` (e `cliente_auth_supabase_fake_test.py`) para registrar `idiomas_otp_por_email` e propagar `idioma_preferido` em `user_metadata` para novos usuários sem `nome_autor_inicial`, espelhando o comportamento real do Supabase GoTrue.
5. Atualizar `editor/release_tools/smoke_test_pacote.py` para registrar e asserir `ultimo_payload_otp.get("data") == {"idioma_preferido": "pt-BR"}` no smoke test real dos binários empacotados (Windows, macOS e Flatpak).
6. Adicionar testes de paridade 1:1 em `editor/core/traducoes_croqui_test.py` e cobrir a jornada ponta a ponta real com os parâmetros exatos de produção em `editor/core/cliente_auth_supabase_test.py`, `editor/core/integracao_auth_supabase_test.py` e `editor/views/tela_de_abertura_test.py`.

## Fora de escopo
- Tradução da interface gráfica do Aresta Editor Desktop (explicitamente fora do escopo da `PMA-0055`).
- Automação recorrente de tradução dos croquis no repositório `aresta_db`.
- Alteração de `public.perfis.idioma_preferido` (`IDIOMA_PREFERIDO_EDITOR = "pt"` permanece inalterado).
