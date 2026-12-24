# editor-autenticacao Specification (Delta PEA-0036)

## ADDED Requirements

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
