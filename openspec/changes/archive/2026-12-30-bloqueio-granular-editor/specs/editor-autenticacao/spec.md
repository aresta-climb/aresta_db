# Spec Delta

## ADDED Requirements

### Requirement: Bloqueio granular de autenticação no Editor via `app_metadata.editor_bloqueado` e tradução de `user_banned`
O Aresta Editor Desktop MUST impedir o login (OTP ou OAuth GitHub) e invalidar sessões locais sempre que o Supabase Auth retornar `app_metadata.editor_bloqueado = true` ou banimento (`user_banned`), exibindo aviso claro em português sem o prefixo `"Código incorreto ou expirado:"` e sem reportar bug interno ao Sentry.

#### Scenario: Tentativa de login por E-mail OTP com `app_metadata.editor_bloqueado = true`
- **WHEN** o usuário informa um código OTP válido na tela de abertura, mas o objeto `user` retornado pelo Supabase Auth contém `app_metadata.editor_bloqueado = true`
- **THEN** o Editor SHALL revogar em *best-effort* a sessão recém-emitida no servidor, recusar a criação de `SessaoUsuario`, exibir aviso modal em português com título `"Acesso Restrito ao Editor"` informando que a conta não está habilitada para utilizar o Aresta Editor, manter o usuário na tela de autenticação e não abrir Issue de erro interno no Sentry

#### Scenario: Tentativa de login com conta banida globalmente no Supabase Auth (`User is banned`)
- **WHEN** o Supabase Auth rejeita a verificação de código OTP ou autenticação retornando `"User is banned"` ou `error_code = "user_banned"`
- **THEN** o Editor SHALL traduzir a mensagem para português brasileiro, exibir aviso modal `"Acesso Restrito ao Editor"` sem rotular a falha como `"Código incorreto ou expirado"` e registrar apenas aviso externo sem abrir Issue de bug interno no Sentry

#### Scenario: Tentativa de login secundário via OAuth GitHub com `app_metadata.editor_bloqueado = true`
- **WHEN** o usuário conclui o redirecionamento OAuth com o GitHub, mas `GET /auth/v1/user` retorna `app_metadata.editor_bloqueado = true`
- **THEN** o Editor SHALL revogar em *best-effort* o token emitido, retornar à tela de seleção de login exibindo aviso `"Acesso Restrito ao Editor"` em português e não abrir Issue de erro interno no Sentry

#### Scenario: Inicialização ou renovação de sessão salva detecta `app_metadata.editor_bloqueado = true`
- **WHEN** o Editor inicia com uma sessão previamente salva no cofre/disco e `GET /auth/v1/user` ou a renovação via `refresh_token` retorna `app_metadata.editor_bloqueado = true` (ou `user_banned`)
- **THEN** a inicialização SHALL limpar imediatamente as credenciais locais persistidas (`limpar_sessao`), emitir a mensagem de restrição em português sem abrir a janela principal do Editor e registrar o evento apenas como falha externa de moderação sem gerar Issue de bug interno no Sentry
