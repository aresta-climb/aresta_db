# editor-autenticacao Specification

## Purpose

Gerencia a autenticação segura do usuário no Aresta Editor, integrando fluxos de login por E-mail OTP e Supabase OAuth com o GitHub, além de persistência e validação contínua de credenciais de sessão.

## Requirements

### Requirement: Persistência de Credenciais
O sistema MUST armazenar a sessão do usuário de forma segura no sistema operacional via `keyring` ou reter em memória caso o cofre esteja indisponível.

#### Scenario: Armazenamento de Sessão Unificada em Keyring
- **WHEN** um novo login for concluído (via E-mail OTP ou GitHub)
- **THEN** a aplicação MUST salvar o token JWT do Supabase, o refresh token e os dados do usuário de forma persistente e criptografada via sistema operacional

#### Scenario: Fallback para Sessão em Memória quando Cofre Indisponível
- **WHEN** um novo login for concluído mas o cofre do sistema estiver trancado ou inacessível
- **THEN** a aplicação MUST reter os dados da sessão em memória para uso contínuo durante a execução atual do aplicativo

### Requirement: Verificação de Disponibilidade do Cofre de Senhas
O sistema MUST consolidar o acesso ao cofre em etapa única na inicialização e alertar o usuário com aviso de sessão temporária apenas quando o desbloqueio do cofre for cancelado ou falhar.

#### Scenario: Cofre trancado ou inacessível na tela de autenticação
- **WHEN** a tela de abertura apresentar a tela de autenticação e o cofre do sistema não tiver sido desbloqueado pelo usuário durante a etapa de inicialização
- **THEN** a interface MUST exibir uma mensagem de aviso informativa: "O cofre de senhas não foi desbloqueado (ação cancelada). Você pode fazer login normalmente, mas sua sessão só será lembrada durante esta execução do app."
- **AND** a aplicação MUST permitir que o usuário faça login normalmente utilizando retenção de sessão em memória RAM durante a execução atual

#### Scenario: Cofre desbloqueado e operacional
- **WHEN** a tela de abertura apresentar a tela de autenticação e o cofre do sistema tiver sido desbloqueado na inicialização
- **THEN** a interface MUST ocultar qualquer aviso sobre cofre e persistir as credenciais normalmente no cofre

### Requirement: Validação de Token Existente
A aplicação MUST validar a sessão armazenada durante a inicialização antes de prosseguir.

#### Scenario: Verificação de Validade de Sessão
- **WHEN** uma sessão for encontrada no keyring local
- **THEN** a aplicação MUST validar se o JWT é válido e executar a renovação transparente via refresh token caso esteja expirado

### Requirement: Login Primário por E-mail OTP
O sistema MUST permitir que o usuário se autentique informando seu e-mail e validando o código de 6 a 8 dígitos enviado pelo Supabase Auth, enviando `data: {"idioma_preferido": "pt-BR"}` no `POST /auth/v1/otp` (tipado via `RequisicaoOtpEmailAuth`/`DadosOtpEmailAuth` de `aresta_api` e derivado de `CATALOGO_IDIOMAS_OFICIAIS_ARESTA`) e controlando a frequência de solicitações via janela deslizante de 6 envios por minuto, preservando `IDIOMA_PREFERIDO_EDITOR = "pt"` em `public.perfis`.

#### Scenario: Envio de Código OTP
- **WHEN** o usuário informa um e-mail válido na `TelaDeAbertura` (ou via `ClienteAuthSupabase.solicitar_codigo_otp`) e solicita o envio do código
- **THEN** a aplicação MUST enviar requisição `POST /auth/v1/otp` ao Supabase Auth com corpo JSON `{"email": "<email>", "create_user": true, "data": {"idioma_preferido": "pt-BR"}}` (sem cabeçalho `Authorization` com chave publicável) e transicionar para o estado de inserção do código
- **AND** o fluxo subsequente de `public.perfis` continua enviando `idioma_preferido = "pt"` (`IDIOMA_PREFERIDO_EDITOR`)

#### Scenario: Janela Deslizante de Reenvio de Código OTP
- **WHEN** o usuário solicita o reenvio de código de acesso
- **THEN** a aplicação MUST permitir até 6 solicitações de envio dentro de uma janela móvel de 60 segundos
- **AND** a aplicação MUST desabilitar o botão de reenvio exibindo contagem regressiva em segundos até a liberação da vaga mais antiga quando o limite de 6 envios na janela for atingido

#### Scenario: Validação do Código OTP com Sucesso
- **WHEN** o usuário digita o código correto de 6 a 8 dígitos
- **THEN** a aplicação MUST validar via POST `/auth/v1/verify`, obter o JWT do Supabase e prosseguir com a sessão do usuário

#### Scenario: Código OTP Inválido ou Expirado
- **WHEN** o usuário digita um código incorreto
- **THEN** a aplicação MUST exibir mensagem de erro amigável e permitir nova tentativa ou reenvio

### Requirement: Login Secundário com GitHub via Supabase OAuth
O sistema MUST permitir que mantenedores se autentiquem com o GitHub através do Supabase OAuth integrado ao GitHub App oficial.

#### Scenario: Fluxo OAuth com Navegador e Servidor Local
- **WHEN** o usuário seleciona a opção "Entrar com GitHub"
- **THEN** a aplicação MUST iniciar um servidor HTTP local efêmero em localhost, abrir o navegador na URL de autorização do Supabase e capturar o JWT do Supabase e o token do GitHub

### Requirement: Leitura fail-closed de `exclusao_agendada_em` e sincronização de `idioma_preferido` via contrato canônico
O Aresta Editor SHALL ler `exclusao_agendada_em` e `idioma_preferido` de `public.perfis` fora da thread de UI (`QThread`) tanto na validação de sessão quanto após login interativo (OTP ou GitHub), persistir `exclusao_agendada_em` na `SessaoUsuario` local e sincronizar `idioma_preferido = "pt"` exclusivamente via `ROTA_UPSERT_PERFIL` quando a resposta fresca do servidor indicar conta ativa (`exclusao_agendada_em is None`) e `idioma_preferido` ausente.

#### Scenario: Login e inicialização hidratam exclusao_agendada_em sem abrir onboarding nem gravar idioma
- **WHEN** um usuário cuja conta está agendada para exclusão faz login (OTP ou GitHub) ou reabre o Editor com sessão válida
- **THEN** o Editor SHALL carregar `exclusao_agendada_em` em `SessaoUsuario`, persistir no `GerenciadorSessao`, pular operações de sincronização Git enquanto bloqueado e jamais tentar gravar `idioma_preferido` ou abrir `DialogoPerfilAutor`

#### Scenario: Falha de rede offline preserva estado em cache, mas erro HTTP 5xx/403/contrato falha fechado
- **WHEN** a consulta a `public.perfis` falha na inicialização por `ConnectionError`/`Timeout` (offline) versus erro HTTP `5xx`, `403` ou resposta fora do contrato
- **THEN** somente erro de transporte offline SHALL preservar o estado de carência previamente salvo na `SessaoUsuario`; erros HTTP `5xx`/`403` ou payload inválido SHALL ser reportados ao Sentry e bloquear o arranque do Editor (fail-closed), jamais liberando acesso com `exclusao_agendada_em = None`

#### Scenario: Conta ativa sem idioma no servidor sincroniza `"pt"` via upsert canônico sem travar arranque
- **WHEN** a resposta fresca de `public.perfis` indica `exclusao_agendada_em is None` e `idioma_preferido` nulo/vazio
- **THEN** o Editor SHALL enviar `POST /rest/v1/perfis?on_conflict=user_id` (`ROTA_UPSERT_PERFIL`) com `idioma_preferido = "pt"`; se essa sincronização auxiliar falhar por erro não-offline, SHALL reportar ao Sentry sem impedir o usuário de abrir o Editor

### Requirement: Portão bloqueante na raiz cobrindo todos os caminhos de entrada do Aresta Editor
Sempre que a sessão autenticada possuir `exclusao_agendada_em` não nulo (lido do servidor ou retido localmente offline), o `ControladorAplicativo` SHALL exibir `DialogoContaExclusaoAgendada` como portão bloqueante antes de abrir `--local-croqui`, `TelaDeCarregamento`, `JanelaPrincipal` ou atender `abrir_croqui_via_mcp`, sem travar a thread de UI e sem deixar processos zumbis após sair da conta.

#### Scenario: Cancelar exclusão reativa a conta e retoma a inicialização completa do Editor
- **WHEN** o usuário no portão bloqueante clica em "Cancelar exclusão e voltar ao Editor" com conectividade ativa
- **THEN** o Editor SHALL invocar `POST /rest/v1/rpc/cancelar_exclusao_minha_conta` em `QThread`, limpar `exclusao_agendada_em` na `SessaoUsuario` persistida e retomar o fluxo normal do Editor

#### Scenario: Tratamento diferenciado de PT404, 401, PGRST202/5xx e offline no cancelamento
- **WHEN** `cancelar_exclusao_minha_conta` retorna (a) HTTP `404` com `code = "PT404"`, (b) HTTP `401`, (c) HTTP `404` com outro código (`PGRST202`) ou `5xx`, ou (d) `ConnectionError`/`Timeout`
- **THEN** (a) SHALL informar que a conta já foi excluída definitivamente e deixar apenas "Sair da conta"; (b) SHALL informar sessão expirada e orientar sair para novo login; (c) SHALL reportar ao Sentry e exibir erro técnico sem afirmar que a conta foi excluída; (d) SHALL informar necessidade de conexão com a internet mantendo o portão bloqueante

#### Scenario: Sair da conta funciona online e offline preservando croquis modificados locais e sem processo zumbi
- **WHEN** o usuário no portão bloqueante clica em "Sair da conta" (online ou offline)
- **THEN** o Editor SHALL limpar imediatamente apenas as credenciais via `gerenciador_sessao.limpar_sessao()`, encerrar eventual `servidor_mcp`, disparar `POST /auth/v1/logout` em `QThread` (reportando apenas `5xx` ao Sentry e ignorando `401`/`403`/offline), preservar byte-a-byte todos os croquis modificados locais no diretório `storage`, retornar para `TelaDeAbertura` sem deixar `_logout_em_andamento` preso e encerrar normalmente se o usuário cancelar a seleção posterior

#### Scenario: Portão bloqueia `--local-croqui`, MCP e fechamento direto encerra o aplicativo
- **WHEN** uma sessão em carência inicia com `--local-croqui`, recebe chamada `abrir_croqui_via_mcp` ou o usuário fecha o diálogo do portão sem cancelar nem sair
- **THEN** `--local-croqui` SHALL passar pelo portão antes de abrir `JanelaPrincipal`, `abrir_croqui_via_mcp` SHALL recusar a abertura, e fechar o diálogo do portão SHALL encerrar a aplicação sem abrir nenhuma janela do Editor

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
