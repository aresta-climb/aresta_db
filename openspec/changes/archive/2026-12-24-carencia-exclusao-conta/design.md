# Design Técnico — Portão Bloqueante de Carência e `idioma_preferido` no Aresta Editor (`PEA-0036`)

## Arquitetura e Decisões (Incorporando Portão 1 `revisor-db`)

1. **Contratos canônicos de `aresta_api` (commit `9430b88` — `PT404`)**:
   - Importa exclusivamente de `aresta_api.openapi.generated.python.perfil` (`ROTA_CONSULTAR_PERFIS`, `ROTA_UPSERT_PERFIL`, `ROTA_CANCELAR_EXCLUSAO_MINHA_CONTA`, `ROTA_ENCERRAR_SESSAO_AUTH`, `LinhaPerfilPublico`) e `aresta_api.openapi.generated.python.identidade_perfil` (`normalizar_idioma_preferido`).
   - **Sem `PATCH` fora do contrato**: `sincronizar_idioma_preferido(jwt, perfil_atual, idioma_preferido)` reutiliza `ROTA_UPSERT_PERFIL` (`POST /rest/v1/perfis?on_conflict=user_id`) enviando a linha completa preservando `autor_id_publico`, `autor_nome_publico`, `avatar_url` e `clube_associacao`.
   - `ErroAutenticacaoSupabase` passa a carregar `codigo_erro: str | None = None` (extraído de `dados.get("code")` do JSON do PostgREST/GoTrue) para distinguir `404` + `codigo_erro == "PT404"` (conta já purgada) de `404` + `PGRST202` (RPC ausente / erro de infraestrutura -> Sentry).
   - Função utilitária `eh_erro_rede_offline(exc: BaseException) -> bool` reconhece estritamente `requests.ConnectionError` e `requests.Timeout` (e `ErroRedeOfflineSupabase` no fake), garantindo separação nítida entre offline e erro HTTP/contrato.

2. **Idioma preferido determinístico (`"pt"`)**:
   - Como o Aresta Editor Desktop possui interface exclusivamente em português brasileiro, a constante canônica é `IDIOMA_PREFERIDO_EDITOR = "pt"` (validada via `normalizar_idioma_preferido("pt")`).
   - A sincronização executa **somente** quando há resposta fresca do servidor (`consultar_perfil_publico`), `exclusao_agendada_em is None`, e `perfil.get("idioma_preferido")` é nulo/vazio (nunca com base no valor em cache).
   - **Política explícita de falha (VIII)**: falha na escrita auxiliar de `idioma_preferido` (quando não-offline) é reportada ao Sentry (`reportar_erro(..., etapa="editor.auth.sincronizar_idioma_preferido")`) e **não** bloqueia o uso do Editor; em contrapartida, falha HTTP `5xx`/`403`/contrato na leitura de `public.perfis` é **fail-closed** (reporta ao Sentry e bloqueia o arranque).

3. **Leitura Fail-Fast em `ClienteAuthSupabase.consultar_perfil_publico()`**:
   - Consulta `?user_id=eq.<uid>&select=user_id,autor_id_publico,autor_nome_publico,avatar_url,clube_associacao,exclusao_agendada_em,idioma_preferido`.
   - Lista vazia (`[]`) = usuário ainda não passou pelo onboarding (`return None`).
   - Se a lista for não-vazia e o objeto estiver corrompido (ex.: `autor_nome_publico` vazio ou `autor_id_publico` inválido), **lança `ErroAutenticacaoSupabase` (Fail-Fast)** em vez de retornar `None` silenciosamente (eliminando o risco de descartar `exclusao_agendada_em`).

4. **Fluxo assíncrono em `QThread` na `TelaDeAbertura` e verificação no `TarefaInicializacao`**:
   - Em `TelaDeAbertura`:
     - `_ao_sucesso_validar_otp` e `_ao_receber_tokens_github` executam `obter_usuario_atual` + `consultar_perfil_publico` em `TarefaAssincrona` (`QThread`), removendo chamadas HTTP síncronas da UI thread e **eliminando todos os `try/except` que engoliam falhas**.
     - Se `perfil_existente` vier com `exclusao_agendada_em` preenchido, conclui imediatamente o login com `SessaoUsuario(..., exclusao_agendada_em=...)` para que o portão bloqueante assuma (sem abrir `DialogoPerfilAutor` e sem tentar upsert).
     - Se `perfil_existente is None` (1º login), abre `DialogoPerfilAutor` na UI thread e, ao confirmar, executa `salvar_perfil_publico(..., idioma_preferido=IDIOMA_PREFERIDO_EDITOR)` em `TarefaAssincrona` (`QThread`); qualquer falha exibe erro + reporta ao Sentry e mantém o usuário no login (sem concluir sessão parcial).
   - Em `TarefaInicializacao.run()`:
     - Valida/renova sessão salva E também re-checa `consultar_perfil_publico` após login interativo quando `user_id` existir (garantindo que nunca haja bypass).
     - Se `consultar_perfil_publico` retornar `401`: tenta renovar sessão 1x; se ainda falhar com `401`, descarta sessão e aciona login interativo.
     - Se `consultar_perfil_publico` falhar com erro offline (`ConnectionError`/`Timeout`): preserva o `sessao.exclusao_agendada_em` já persistido no cofre.
     - Se `consultar_perfil_publico` falhar com erro HTTP `5xx`/`403` ou contrato inválido: reporta ao Sentry e emite `self.erro.emit(...)` (**fail-closed**).
     - Se a sessão resultar em `exclusao_agendada_em` não nulo: persiste a sessão atualizada no `gerenciador_sessao`, **pula clone/fetch Git e pré-aquecimento** e emite `self.sucesso.emit()` imediatamente para exibir o portão bloqueante sem demora.

5. **Portão bloqueante em todos os caminhos (`DialogoContaExclusaoAgendada` + `ControladorAplicativo`)**:
   - `DialogoContaExclusaoAgendada` (em `editor/views/dialogos/dialogo_conta_exclusao_agendada.py`):
     - Faz parse *Fail-Fast* de `exclusao_agendada_em` (ISO-8601 UTC via `datetime.fromisoformat`, convertendo `.astimezone()` para horário local formatado `DD/MM/AAAA às HH:MM`).
     - Ação **"Cancelar exclusão e voltar ao Editor"**: executa `cliente_auth.cancelar_exclusao_minha_conta(jwt)` em `TarefaAssincrona` (`QThread`). Trata `404/PT404` (conta já excluída -> desabilita botão cancelar), `401` (sessão expirada -> orienta sair), `ConnectionError`/`Timeout` (offline), e outros `404`/`5xx` (reporta ao Sentry via `reportar_erro`).
     - Ação **"Sair da conta"**: dispara `cliente_auth.encerrar_sessao(jwt)` em `QThread` (reportando apenas `5xx`/inesperados ao Sentry; `401`/`403`/offline ignorados) e sinaliza saída imediata para `ControladorAplicativo` sem bloquear 15s a thread de UI.
     - Encerramento seguro das threads ativas em `closeEvent`.
   - `ControladorAplicativo` (`editor/main.py`):
     - Em `executar_selecao()`: **antes** de `if self._caminho_croqui_local is not None:`, fecha `self.abertura` se necessário e checa `sessao.exclusao_agendada_em`.
     - Se bloqueado: executa `DialogoContaExclusaoAgendada`.
       - Resultado `CANCELOU_EXCLUSAO`: limpa `sessao.exclusao_agendada_em = None`, salva em `gerenciador_sessao` e reinicia `iniciar_inicializacao()` (para concluir git sync e abrir o Editor normalmente).
       - Resultado `SAIU_DA_CONTA`: chama `_sair_da_conta_do_portao()` -> `encerrar_servidor_mcp()`, `gerenciador_sessao.limpar_sessao()` (jamais toca em `storage`), mantém `_logout_em_andamento = False` (sem processo zumbi!) e chama `iniciar_inicializacao()`.
       - Fechou diálogo (`FECHOU`): chama `encerrar_servidores_locais()` + `QApplication.quit()` sem abrir o Editor.
     - Em `ao_solicitar_logout()`: também encerra `self.encerrar_servidor_mcp()`.
     - Em `abrir_croqui_via_mcp()`: se a sessão ativa possuir `exclusao_agendada_em` não nulo, recusa imediatamente retornando `{"janela_aberta": False, "nova_janela": False, "erro": "conta_exclusao_agendada"}`.
     - Escoteiro em `ao_login_concluido`: substitui `print(...)` por `obter_logger("main").info(...)`.

6. **Fora de escopo explicitamente documentado (PEA-0036)**:
   - Detecção em tempo real enquanto `JanelaPrincipal` já está aberta (a próxima sincronização/reabertura ou revogação global de sessão do Supabase Auth força reautenticação e passa pelo portão).
   - Modo CLI `--headless` (não realiza autenticação de usuário nem abre interface gráfica).

7. **Estratégia de Testes sem Mocks (Princípios III, IV, V e VII)**:
   - Todos os testes novos e trechos tocados usam exclusivamente instâncias reais, `ClienteAuthSupabaseFake`, `GerenciadorSessao(usar_memoria=True)` / `GerenciadorSessaoFake`, micro-servidor HTTP local (`ThreadingHTTPServer` em `127.0.0.1:0`) e `tmp_path` real com `GerenciadorCaminhos` contendo croqui modificado validado byte-a-byte antes e depois de "Sair da conta".
