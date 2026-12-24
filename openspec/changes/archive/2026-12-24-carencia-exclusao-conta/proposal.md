# Proposal — Portão Bloqueante de Carência de Exclusão de Conta (7 Dias) e `idioma_preferido` no Aresta Editor (`PEA-0036`)

## Why

A **PEA-0036** instituiu a carência de 7 dias na exclusão de conta em todo o ecossistema Aresta Climb. Para impedir que uma conta agendada para exclusão continue autenticada editando ou submetendo sugestões pelo Aresta Editor Desktop, o Editor precisa ler `exclusao_agendada_em` de `public.perfis` em modo *fail-closed*, apresentar um portão bloqueante na raiz antes de liberar `TelaDeCarregamento`, `JanelaPrincipal`, `--local-croqui` ou abertura via MCP, permitir o cancelamento da exclusão (`cancelar_exclusao_minha_conta`) ou a saída segura da conta (online ou offline) preservando intactos os croquis locais modificados no workspace, além de sincronizar `idioma_preferido = "pt"` via `ROTA_UPSERT_PERFIL` quando a conta estiver ativa e sem idioma gravado no servidor.

## What Changes

- Atualizar submódulo `aresta_api` para o commit `9430b88` (`aresta_api#41`, `perfil.yaml` v3.0.0 com `PT404` documentado e `identidade_perfil.py` da `PEA-0036`).
- Evoluir `SessaoUsuario` (`editor/core/gerenciador_sessao.py`) para persistir `exclusao_agendada_em: str | None = None` e `idioma_preferido: str | None = None` no cofre local (para retenção offline do portão).
- Evoluir `ErroAutenticacaoSupabase`, `ClienteAuthSupabase` (`editor/core/cliente_auth_supabase.py`) e `ClienteAuthSupabaseFake` (`editor/core/cliente_auth_supabase_fake.py`) para:
  - Expor `codigo_erro: str | None` extraído de `code` do JSON PostgREST (distinguindo `PT404` de outros `404` como `PGRST202`);
  - Ler `exclusao_agendada_em` e `idioma_preferido` em `consultar_perfil_publico()` com validação *Fail-Fast* (jamais descartar linha malformada como `None`);
  - Enviar `idioma_preferido` normalizado (`normalizar_idioma_preferido`) exclusivamente via `ROTA_UPSERT_PERFIL` (`POST /rest/v1/perfis?on_conflict=user_id`, sem `PATCH` fora do contrato) em `salvar_perfil_publico()` e `sincronizar_idioma_preferido()`;
  - Chamar `cancelar_exclusao_minha_conta(jwt)` (`ROTA_CANCELAR_EXCLUSAO_MINHA_CONTA`) e `encerrar_sessao(jwt, escopo="local")` (`ROTA_ENCERRAR_SESSAO_AUTH`).
- Mover chamadas HTTP de `_reconciliar_perfil_login` e `obter_usuario_atual` (OAuth GitHub) em `editor/views/tela_de_abertura.py` para `TarefaAssincrona` (`QThread`), removendo os `try/except` que engoliam falhas de consulta/upsert.
- Criar o diálogo modal bloqueante `DialogoContaExclusaoAgendada` (`editor/views/dialogos/dialogo_conta_exclusao_agendada.py`) exibindo a data prevista convertida de UTC para horário local e oferecendo:
  - **Cancelar exclusão e voltar ao Editor** (em `QThread`, tratando `404/PT404` como conta já purgada, `401` como sessão expirada, offline como erro de rede e demais erros `404/PGRST202`/`5xx` com relato ao Sentry sem falsamente dizer que a conta foi excluída);
  - **Sair da conta** (limpa imediatamente `gerenciador_sessao.limpar_sessao()` preservando croquis locais e dispara `encerrar_sessao` em `QThread` sem travar a UI, relatando erros `5xx` ao Sentry e ignorando `401`/`403`/offline).
- Integrar verificação *fail-closed* em `TarefaInicializacao` (inclusive re-checando após login interativo e pulando clone/fetch Git quando a conta estiver em carência) e portão bloqueante na raiz em `ControladorAplicativo` antes de `--local-croqui`, `TelaDeCarregamento`, `JanelaPrincipal` e `abrir_croqui_via_mcp`, com encerramento do `servidor_mcp` no logout e caminho de reinício próprio sem deixar `_logout_em_andamento` preso.

## Capabilities

### Modified Capabilities
- `editor-autenticacao`: leitura *fail-closed* de `exclusao_agendada_em`, sincronização de `idioma_preferido = "pt"` via upsert canônico, login assíncrono em `QThread`, portão bloqueante em todos os caminhos de entrada do Editor (incluindo `--local-croqui`, MCP e offline) e saída preservando croquis locais modificados.

## Impact

- `aresta_api` (submódulo em `9430b88`)
- `editor/core/gerenciador_sessao.py` + `gerenciador_sessao_test.py`
- `editor/core/cliente_auth_supabase.py` + `cliente_auth_supabase_fake.py` + `*_test.py`
- `editor/core/worker.py` + `worker_test.py`
- `editor/views/dialogos/dialogo_conta_exclusao_agendada.py` + `dialogo_conta_exclusao_agendada_test.py`
- `editor/views/tela_de_abertura.py` + `tela_de_abertura_test.py`
- `editor/main.py` + `main_test.py`
- `editor/README.md`
