# Proposal

## Why

O Aresta Editor Desktop e o aplicativo móvel `aresta_app` compartilham a mesma identidade em `auth.users` do Supabase Auth. Hoje, restringir um usuário via `banned_until` global bloqueia também seu acesso como escalador no aplicativo móvel e ainda exibe no diálogo de login do Editor a mensagem crua em inglês do GoTrue (`Código incorreto ou expirado: User is banned`), disparando um falso erro interno no Sentry. Precisamos que o Editor reconheça a flag administrativa `app_metadata.editor_bloqueado` (além de traduzir `user_banned`) para impedir login e invalidar sessões salvas localmente com aviso claro em português e sem poluir o Sentry, permitindo que a conta permaneça desbanida no Supabase para uso normal no `aresta_app`.

> **Governança PMA:** Dispensa explícita de PMA aprovada diretamente pelo mantenedor (`Renato Utsch`) por tratar-se de ajuste interno de moderação operacional e tratamento de erro de autenticação no Editor Desktop, alinhado com a validação server-side correspondente em `aresta_backend`.

## What Changes

- Adicionar em `editor/core/cliente_auth_supabase.py` a exceção tipada de domínio `ErroContaBloqueadaEditor(ErroAutenticacaoSupabase)`, a tradução amigável em português para `"user is banned"` (`"Esta conta não está habilitada para utilizar o Aresta Editor."`) e a verificação fail-closed de `user.app_metadata.editor_bloqueado === True` nos fluxos `verificar_codigo_otp`, `renovar_sessao` e `obter_usuario_atual` (encerrando em *best-effort* a sessão recém-emitida quando um token tiver acabado de ser gerado no login/refresh).
- Tratar `ErroContaBloqueadaEditor` (e `codigo_erro == "user_banned"`) em `editor/views/tela_de_abertura.py` (login por E-mail OTP e login OAuth GitHub) exibindo diálogo de aviso dedicado (`"Acesso Restrito ao Editor"`, sem o prefixo enganoso `"Código incorreto ou expirado:"`) e registrando apenas breadcrumb/métrica externa sem abrir Issue espúria de bug interno no Sentry.
- Tratar `ErroContaBloqueadaEditor` na inicialização e renovação de sessão em `editor/core/worker.py` (`TarefaInicializacao`), purgando imediatamente a sessão local persistida (`gerenciador_sessao.limpar_sessao()`), registrando falha externa (`categoria="conta_bloqueada_editor"`) sem abrir Issue no Sentry e bloqueando o arranque autenticado sem tentar fallback indevido.
- Atualizar `ClienteAuthSupabaseFake` (+ `cliente_auth_supabase_fake_test.py`) para suportar simulação determinística de `editor_bloqueado` em `app_metadata` e validar a jornada completa (incluindo Robô Caótico / invariantes de sessão).

## Capabilities

### New Capabilities
<!-- Nenhuma nova capability isolada; estende diretamente o domínio existente `editor-autenticacao`. -->

### Modified Capabilities
- `editor-autenticacao`: Adiciona requisitos de bloqueio granular da conta no Aresta Editor via `app_metadata.editor_bloqueado` (e tratamento traduzido de `user_banned`) no login OTP, OAuth GitHub e validação/renovação de sessão salva, com limpeza imediata do cofre local e classificação fora de bugs internos no Sentry.

## Impact

- **Código afetado (`aresta_db`)**:
  - `editor/core/cliente_auth_supabase.py` (+ `cliente_auth_supabase_test.py`)
  - `editor/core/cliente_auth_supabase_fake.py` (+ `cliente_auth_supabase_fake_test.py`)
  - `editor/core/worker.py` (+ `worker_test.py`)
  - `editor/views/tela_de_abertura.py` (+ `tela_de_abertura_test.py`)
  - `editor/caos/` (cobertura/ação determinística ou invariante no harness, conforme aplicável)
- **Compatibilidade**: Versões antigas do Editor já instaladas em máquinas de usuários ficam simultaneamente bloqueadas no servidor (`git-proxy`, `create-pr` e `previa` em `aresta_backend`), enquanto a nova versão do Editor barra já na porta de autenticação e purga sessões salvas.
