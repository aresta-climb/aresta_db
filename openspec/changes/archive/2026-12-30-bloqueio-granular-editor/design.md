# Design

## Context

Consultar `proposal.md` para a motivação. Hoje, no Aresta Editor Desktop:
- `ClienteAuthSupabase` (`editor/core/cliente_auth_supabase.py`) valida OTP em `verificar_codigo_otp`, renova tokens em `renovar_sessao` e consulta o usuário em `obter_usuario_atual`. Os três endpoints do Supabase GoTrue retornam o dicionário `user` (diretamente em `/auth/v1/user` ou na chave `"user"` em `/auth/v1/verify` e `/auth/v1/token?grant_type=refresh_token`), incluindo `app_metadata` (`raw_app_meta_data`).
- `traduzir_mensagem_erro_supabase` ainda não traduz `"user is banned"`, fazendo `TelaDeAbertura._ao_erro_validar_otp` exibir `"Código incorreto ou expirado:\nUser is banned"` via `exibir_erro` (que classifica HTTP `400`/`403` como `interna_editor` e abre Issue falsa no Sentry).
- Em `TarefaInicializacao` (`editor/core/worker.py`), se `obter_usuario_atual` lançar `ErroAutenticacaoSupabase` com status `403`, `eh_erro_jwt_ou_sessao_expirada(..., permitir_403_auth=True)` trata qualquer `403` como token expirado e tenta `_renovar_tokens_sessao`; e se não for tratado como exceção tipada de bloqueio, um erro não-expirado dispara `reportar_erro` (`interna_editor`) no Sentry sem limpar o `.sessao_auth.enc` do disco.

## Goals / Non-Goals

**Goals:**
- Introduzir exceção tipada `ErroContaBloqueadaEditor(ErroAutenticacaoSupabase)` (Princípio VIII do `AGENTS.md`: distinção estrita via `isinstance`, zero matching por substring em exceções embrulhadas).
- Bloquear imediatamente `verificar_codigo_otp`, `renovar_sessao` e `obter_usuario_atual` quando `app_metadata.editor_bloqueado is True` (ou quando GoTrue retornar `error_code == "user_banned"` / `"user is banned"`).
- Revogar em *best-effort* no GoTrue (`POST /auth/v1/logout?scope=local`) qualquer `access_token` recém-emitido por `verificar_codigo_otp` ou `renovar_sessao` quando `editor_bloqueado` for detectado, evitando deixar sessão válida pendurada.
- Limpar imediatamente a sessão persistida (`gerenciador_sessao.limpar_sessao()`) na inicialização quando uma conta previamente logada passar a ter `editor_bloqueado = True`, sem reportar Issue ao Sentry.
- Exibir aviso claro em português (`"Acesso Restrito ao Editor"`) na `TelaDeAbertura` tanto no fluxo OTP quanto no fluxo OAuth GitHub.

**Non-Goals:**
- Impedir leitura offline de arquivos YAML públicos direto pelo sistema de arquivos fora do fluxo autenticado (a barreira de segurança autoritativa contra publicação/prévia reside em `aresta_backend`: `git-proxy`, `create-pr` e `previa`).
- Alterar o fluxo de carência de exclusão de conta (`exclusao_agendada_em` / `DialogoContaExclusaoAgendada`).

## Decisions

### 1. Exceção tipada `ErroContaBloqueadaEditor` em `cliente_auth_supabase.py`
- **Decisão**:
  - Definir `MENSAGEM_CONTA_BLOQUEADA_EDITOR = "Esta conta não está habilitada para utilizar o Aresta Editor."` e `CODIGO_ERRO_CONTA_BLOQUEADA_EDITOR = "editor_bloqueado"`.
  - Criar `class ErroContaBloqueadaEditor(ErroAutenticacaoSupabase)` inicializada por padrão com `MENSAGEM_CONTA_BLOQUEADA_EDITOR`, `codigo_status=403` e `codigo_erro=CODIGO_ERRO_CONTA_BLOQUEADA_EDITOR`.
  - Em `_tratar_resposta`, quando `!resposta.ok` e `codigo_erro == "user_banned"` (ou `"user is banned"` na mensagem do GoTrue), lançar diretamente `ErroContaBloqueadaEditor` (e incluir `"user is banned": MENSAGEM_CONTA_BLOQUEADA_EDITOR` em `traduzir_mensagem_erro_supabase`).
  - Criar função pura `usuario_possui_bloqueio_editor(dados_usuario: Any) -> bool` que retorna `True` estritamente quando `isinstance(dados_usuario, dict)`, ` isinstance(dados_usuario.get("app_metadata"), dict)` e `dados_usuario["app_metadata"].get("editor_bloqueado") is True`.
  - Em `verificar_codigo_otp` e `renovar_sessao`: extrair `dados.get("user")`; se `usuario_possui_bloqueio_editor(usuario)` for `True`, tentar revogar `dados.get("access_token")` via `self.encerrar_sessao(jwt, escopo="local")` protegendo contra falhas de rede/HTTP com log explícito (`logger.warning`), e lançar `ErroContaBloqueadaEditor()`.
  - Em `obter_usuario_atual`: se `usuario_possui_bloqueio_editor(dados)` for `True`, lançar `ErroContaBloqueadaEditor()`.
  - Em `eh_erro_jwt_ou_sessao_expirada`: retornar `False` imediatamente se `isinstance(exc, ErroContaBloqueadaEditor)`, garantindo que um `403` de conta bloqueada jamais seja confundido com `403 bad_jwt` de token expirado!

### 2. Tratamento sem ruído no Sentry em `TarefaInicializacao` e `TelaDeAbertura`
- **Decisão**:
  - Em `TarefaInicializacao.run` e `_renovar_tokens_sessao` (`editor/core/worker.py`): capturar `isinstance(exc, ErroContaBloqueadaEditor)` explicitamente antes da ramificação de `ErroAutenticacaoSupabase` genérico; chamar `self.gerenciador_sessao.limpar_sessao()`, registrar `registrar_falha_externa(etapa=..., categoria="conta_bloqueada_editor", erro=exc, mensagem=...)` e chamar `self._emitir_erro(str(exc), ja_reportado=True)` encerrando a inicialização sem abrir Issue no Sentry.
  - Em `TelaDeAbertura._ao_erro_validar_otp` e `_ao_erro_oauth` (`editor/views/tela_de_abertura.py`): se `isinstance(excecao, ErroContaBloqueadaEditor)`, exibir `exibir_aviso(self, "Acesso Restrito ao Editor", str(excecao), etapa=..., categoria_externa="conta_bloqueada_editor", erro=excecao)` (sem `"Código incorreto ou expirado:"` e sem `exibir_erro`).

### 3. Matriz de Integração Transversal (`aresta_db`)

| Dimensão Transversal | Como esta mudança se integra com o restante do repositório |
| :--- | :--- |
| **Criação do zero (`criar_novo_croqui`)** | N/A após login: contas bloqueadas são barradas antes de instanciar `JanelaPrincipal`; contas normais não sofrem nenhuma alteração. |
| **Carregamento (`TelaDeAbertura` / `TarefaInicializacao`)** | Login OTP, login OAuth GitHub e sessão salva em `.sessao_auth.enc` verificam `editor_bloqueado`, limpam credenciais locais quando bloqueado e exibem aviso em português na thread de UI via sinais Qt (`@Slot`). |
| **Edição / Exclusão / Renomeação de itens** | Sem impacto: nenhuma estrutura Protobuf, YAML ou `CroquiController` é alterada. |
| **Persistência em background (`TarefaSalvamento`)** | Sem impacto; toda chamada HTTP nova/existente de auth permanece 100% em `QThread` (`TarefaAssincrona` / `TarefaInicializacao`), mantendo `0ms` de I/O na UI thread. |
| **Recompilação experimental e Prévia** | Caso um binário antigo tente prévia/publicação, o backend (`previa`, `git-proxy`, `create-pr`) recusa com HTTP `403`; no binário novo, a sessão já é barrada na entrada. |
| **Descarte e Recuperação de Diário** | `limpar_sessao()` remove apenas `.sessao_auth.enc`, preservando intactos quaisquer rascunhos locais e diários de recuperação no diretório `storage` do usuário. |
| **Teardown / Encerramento (`encerrar`)** | No OAuth GitHub bloqueado, `voltar_para_selecao()` restaura o estado limpo da `TelaDeAbertura`; na `TarefaInicializacao`, o encerramento emite `erro` com `ja_reportado=True` sem threads órfãs. |
| **UX / Atalhos globais / i18n** | Mensagens 100% em português brasileiro, substituindo `"Código incorreto ou expirado: User is banned"` por `"Acesso Restrito ao Editor"`. |
| **Robô Caótico (`editor/caos/`)** | `ClienteAuthSupabaseFake` ganha suporte determinístico a `definir_bloqueio_editor(email_ou_user_id, bloqueado=True)` espelhado em `cliente_auth_supabase_fake_test.py` sem afetar seeds saudáveis existentes do `MotorRoboCaoticoQt`. |
| **Smoke Test pós-build (`smoke_test_pacote.py`)** | `N/A` para adição de novo passo de empacotamento binário: não adiciona novos pacotes, assets ou dependências nativas (os testes existentes de smoke continuam validando o pacote com conta saudável, e `ClienteAuthSupabaseFake` permanece estritamente `*_fake.py` fora de imports de produção). |

## Risks / Trade-offs

- **[Risco] `eh_erro_jwt_ou_sessao_expirada(..., permitir_403_auth=True)` confundir `403` de `ErroContaBloqueadaEditor` com `403 bad_jwt` e entrar em tentativa inútil de refresh** → **Mitigação**: `eh_erro_jwt_ou_sessao_expirada` verifica explicitamente `if isinstance(exc, ErroContaBloqueadaEditor): return False` na primeira linha.
- **[Risco] Exceção `except Exception` ampla no logout *best-effort* violar o validador AST do CI (`test_proibicao_except_amplo_sem_observabilidade`)** → **Mitigação**: Registrar chamada direta a `obter_logger("auth_supabase").warning(...)` dentro do bloco `except` conforme exigido pelo Princípio VIII do `AGENTS.md`.
