# Tasks

## 1. Cliente de Autenticação Supabase e Fake Determinístico (`editor/core`)

- [x] 1.1 Estender `ClienteAuthSupabaseFake` (`editor/core/cliente_auth_supabase_fake.py`) com suporte determinístico a `definir_bloqueio_editor` (`app_metadata.editor_bloqueado`) e simulação de `user_banned` em `verificar_codigo_otp`, `renovar_sessao` e `obter_usuario_atual`, validando o contrato em `editor/core/cliente_auth_supabase_fake_test.py` via `uv run pytest editor/core/cliente_auth_supabase_fake_test.py`.
- [x] 1.2 Escrever testes TDD (*Red* → *Green*) em `editor/core/cliente_auth_supabase_test.py` e implementar em `editor/core/cliente_auth_supabase.py` a exceção tipada `ErroContaBloqueadaEditor`, `usuario_possui_bloqueio_editor`, a tradução de `"user is banned"`, a exclusão de `ErroContaBloqueadaEditor` em `eh_erro_jwt_ou_sessao_expirada` e a revogação *best-effort* de sessão recém-emitida (com log observável no `except`), verificando 100% de cobertura do módulo com `uv run pytest --cov=editor.core.cliente_auth_supabase editor/core/cliente_auth_supabase_test.py`.

## 2. Inicialização, Renovação de Sessão e Purga do Cofre Local (`editor/core/worker.py`)

- [x] 2.1 Escrever testes TDD (*Red* → *Green*) em `editor/core/worker_test.py` cobrindo inicialização com sessão salva cuja conta passou a ter `editor_bloqueado = True` (tanto em `obter_usuario_atual` quanto em `renovar_tokens_sessao`), e implementar em `editor/core/worker.py` a limpeza imediata de `gerenciador_sessao.limpar_sessao()`, registro em `registrar_falha_externa(categoria="conta_bloqueada_editor")` e emissão de erro com `ja_reportado=True` sem abrir Issue no Sentry, verificando com `uv run pytest editor/core/worker_test.py`.

## 3. Fluxos de UI na Tela de Abertura e Jornada Ponta a Ponta (`editor/views/tela_de_abertura.py`)

- [x] 3.1 Escrever testes TDD (*Red* → *Green*) em `editor/views/tela_de_abertura_test.py` (cobrindo jornada ponta a ponta de login por E-mail OTP com `editor_bloqueado`, login OTP com `user_banned` e login OAuth GitHub com `editor_bloqueado`) e implementar em `editor/views/tela_de_abertura.py` a exibição de `exibir_aviso` com título `"Acesso Restrito ao Editor"` (sem `"Código incorreto ou expirado:"` e sem disparo de `exibir_erro` no Sentry), atualizando `README.md` pertinente se aplicável e verificando com `uv run pytest editor/views/tela_de_abertura_test.py`.

## 4. Integração com Robô Caótico, Tipagem Estrita e Validação Transversal

- [x] 4.1 Validar compatibilidade com o Robô Caótico (`editor/caos/`) adicionando/executando teste de invariante com `ClienteAuthSupabaseFake` e verificando que seeds saudáveis do `MotorRoboCaoticoQt` permanecem íntegras, além de confirmar isolamento estrito de `*_fake.py` fora de módulos de produção (`smoke_test_pacote.py` declarado `N/A` para novos pacotes nativos no `design.md`).
- [x] 4.2 Executar `uv run ruff check`, `uv run mypy` nos módulos de produção modificados e `uv run pytest` com cobertura integral + validadores AST de observabilidade Sentry, confirmando 100% de aprovação sem regressões.

## Workflow follow-up

- Abrir Pull Request em `aresta-climb/aresta_db` com commits assinados via DCO (`git commit -s`) e seção `## Governança PMA` contendo literalmente `- [x] **Dispensa PMA**`.
- Arquivar a mudança OpenSpec (`openspec archive bloqueio-granular-editor`) conforme o fluxo do repositório e aguardar confirmação do mantenedor para merge.
