# Especificação Delta: Autenticação do Aresta Editor (`editor-autenticacao`)

## MODIFIED Requirements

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
