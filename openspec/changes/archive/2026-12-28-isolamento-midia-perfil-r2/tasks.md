# Tasks

## 1. Guarda Arquitetural, Testes e `ClienteAuthSupabase` + Fake (TDD)

- [x] 1.1 Atualizar `tests/fronteiras_contratos_aresta_api_test.py` adicionando `"perfil.arestaclimb.com"` e `"serving.arestaclimb.com/perfil/"` em `TRECHOS_ROTAS_E_HOSTS_PROIBIDOS` e cobrindo ambos em `test_inspecao_ast_ignora_docstrings_e_detecta_literais_reais`.
- [x] 1.2 Atualizar `editor/core/cliente_auth_supabase_test.py`, `editor/core/cliente_auth_supabase_fake_test.py` e `editor/views/dialogos/dialogo_perfil_autor_test.py` (Red) para `https://perfil.arestaclimb.com/{autor_id}/avatar.webp`, cobrindo preservação loopback do próprio `autor_id`, rejeição de `autor_id` alheio, origem divergente em 2º `ServidorHttpCoreFake`, caminho legado de 3 segmentos no loopback, literal `serving.arestaclimb.com/perfil/` sem acionar DNS externo e rejeição de URLs legadas/OAuth no `ClienteAuthSupabaseFake`.
- [x] 1.3 Atualizar `editor/core/cliente_auth_supabase.py` e `editor/core/cliente_auth_supabase_fake.py` (Green) com `base_url=self.url_midia_perfil`, verificação de posse `endereco.autor_id_publico == autor_id`, `url_midia_perfil` configurável no Fake e atualização da docstring de `remover_midia_perfil_r2`.

## 2. Validação Completa (`aresta_db`)

- [x] 2.1 Executar `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest tests/fronteiras_contratos_aresta_api_test.py tests/tipagem_estatica_test.py scripts/codebase_headers_test.py tests/governanca_testes_test.py editor/core/cliente_auth_supabase_test.py editor/core/cliente_auth_supabase_fake_test.py editor/core/integracao_auth_supabase_test.py editor/views/dialogos/dialogo_perfil_autor_test.py editor/views/tela_de_abertura_test.py --cov=editor.core.cliente_auth_supabase --cov=editor.core.cliente_auth_supabase_fake --cov-branch --cov-report=term-missing`, confirmando 100% verde e cobertura integral.
