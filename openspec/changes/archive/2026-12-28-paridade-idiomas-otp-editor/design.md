# Design Técnico: Paridade Canônica de Idiomas e `data.idioma_preferido` no Login OTP (`PMA-0055` — PR 4)

## Arquitetura da Mudança

### 1. Fonte Única de Idiomas em `editor/core/traducoes_croqui.py`
- Importa `CATALOGO_IDIOMAS_OFICIAIS_ARESTA` de `aresta_api.openapi.generated.python.idiomas_oficiais`.
- Deriva em tempo de carga do módulo (custo `O(9)`, zero I/O):
  - `IDIOMAS_SUPORTADOS: tuple[str, ...] = tuple(item.codigo_bcp47 for item in CATALOGO_IDIOMAS_OFICIAIS_ARESTA)`
  - `IDIOMAS_SUPORTADOS_SET: frozenset[str] = frozenset(IDIOMAS_SUPORTADOS)`
  - `NOMES_AUTONIMOS_IDIOMAS: dict[str, str] = {item.codigo_bcp47: item.nome_autonimo for item in CATALOGO_IDIOMAS_OFICIAIS_ARESTA}`
  - `_CODIGOS_BASE_RTL: frozenset[str] = frozenset(item.codigo_base for item in CATALOGO_IDIOMAS_OFICIAIS_ARESTA if item.eh_rtl)`
  - `IDIOMA_ORIGINAL_PADRAO: str = next(item.codigo_bcp47 for item in CATALOGO_IDIOMAS_OFICIAIS_ARESTA if item.codigo_base == "pt")`
- Expõe `idioma_eh_rtl(idioma: str) -> bool` sem ramificações extras nem fallbacks não solicitados:
  ```python
  def idioma_eh_rtl(idioma: str) -> bool:
      """Retorna True quando o idioma pertence ao conjunto RTL oficial de `aresta_api`."""
      return normalizar_tag_bcp47(idioma).split("-", 1)[0] in _CODIGOS_BASE_RTL
  ```
  Como `normalizar_tag_bcp47` já normaliza `""`, espaços, `_` → `-` e subtags (`ar`, `AR`, `ar-SA`, `ar_EG`) retornando `""` para tags inválidas, essa expressão mantém `0` branches extras descobertas.
- Atualiza `editor/views/componentes/botao_traducoes_inline.py:177` e `editor/views/widget_editor_traducoes.py:540` para invocar `idioma_eh_rtl(...)`.
- Atualiza `serving/renderizador_resumo_pr_lib.py:325` (`_idioma_eh_rtl`) para compor `idioma_eh_rtl(idioma) or codigo_base in {"he", "fa", "ur"}`, preservando suporte a idiomas originais RTL fora dos 9 oficiais sem risco de deriva futura caso o catálogo oficial adicione outro idioma RTL.

### 2. Payload OTP Tipado em `editor/core/cliente_auth_supabase.py`
- Importa `CATALOGO_IDIOMAS_OFICIAIS_ARESTA` de `aresta_api.openapi.generated.python.idiomas_oficiais` e `DadosOtpEmailAuth` de `aresta_api.openapi.generated.python.perfil`.
- Mantém `IDIOMA_PREFERIDO_EDITOR: str = "pt"` inalterado para a coluna/política existente de `public.perfis.idioma_preferido` (usada por `tela_de_abertura.py` e `worker.py`).
- Define `IDIOMA_OTP_EDITOR_BCP47: str = next(item.codigo_bcp47 for item in CATALOGO_IDIOMAS_OFICIAIS_ARESTA if item.codigo_base == IDIOMA_PREFERIDO_EDITOR)` (`"pt-BR"`), derivando o valor diretamente do catálogo canônico.
- Em `ClienteAuthSupabase.solicitar_codigo_otp(self, email: str) -> bool`:
  ```python
  dados_otp: DadosOtpEmailAuth = {"idioma_preferido": IDIOMA_OTP_EDITOR_BCP47}
  payload: RequisicaoOtpEmailAuth = {
      "email": email.strip(),
      "create_user": True,
      "data": dados_otp,
  }
  ```
- Em `ClienteAuthSupabaseFake`:
  - `solicitar_codigo_otp(self, email: str) -> bool` registra `self.idiomas_otp_por_email[email_limpo] = IDIOMA_OTP_EDITOR_BCP47`.
  - `verificar_codigo_otp(self, email: str, token: str)` propaga `idiomas_otp_por_email[email_limpo]` para `usuario["user_metadata"]["idioma_preferido"]` quando o usuário novo não possui `nome_autor_inicial` e solicitou OTP previamente, espelhando o GoTrue real sem quebrar testes existentes.

## Matriz de Integração Transversal

| Dimensão do Repositório | Impacto / Integração | Verificação |
|---|---|---|
| **Criação do zero / Carregamento / Edição** (`croqui_experimental.py`, `carregador_croqui.py`, `protobuf_widget_factory.py`) | Todos importam `IDIOMA_ORIGINAL_PADRAO`, `IDIOMAS_SUPORTADOS` e `rotulo_idioma` de `editor/core/traducoes_croqui.py`; valores em runtime permanecem idênticos (`pt-BR`, 9 tags BCP 47, mesmos rótulos autônimos), garantidos por paridade contra `aresta_api`. | `traducoes_croqui_test.py`, `croqui_experimental_test.py`, `protobuf_widget_factory_test.py` |
| **Exclusão / Renomeação / Persistência em background / Recompilação / Descarte / Diário** | Nenhuma alteração no formato YAML/Protobuf, na pilha `QUndoCommand`, na `TarefaSalvamento` ou no diário de recuperação. | Regressão via `pytest` em `editor/core/` e `scripts/deploy_generated_test.py` |
| **Autenticação e Tela de Abertura (`tela_de_abertura.py`, `worker.py`)** | `tela_de_abertura.py:682` chama `self.cliente_auth.solicitar_codigo_otp` em `TarefaAssincrona` (`QThread`, sem bloquear a UI thread) e envia `idioma_preferido=IDIOMA_PREFERIDO_EDITOR` (`"pt"`) em `salvar_perfil_publico` (`linha 921`). | `cliente_auth_supabase_test.py`, `cliente_auth_supabase_fake_test.py`, `tela_de_abertura_test.py` (capturando e asserindo JSON real do `POST /auth/v1/otp` disparado via `TelaDeAbertura.solicitar_otp()`) |
| **Jornada Ponta a Ponta Real (`integracao_auth_supabase_test.py` + `tela_de_abertura_test.py`)** | `integracao_auth_supabase_test.py` exercita `solicitar_codigo_otp` → `verificar_codigo_otp` → `consultar_perfil_publico` → `salvar_perfil_publico(..., idioma_preferido=IDIOMA_PREFERIDO_EDITOR)` → `GerenciadorSessao` com os **mesmos parâmetros reais de `TelaDeAbertura`**, asserindo simultaneamente em `servidor_http.requisicoes` que `POST /auth/v1/otp` levou `data == {"idioma_preferido": "pt-BR"}` e `POST /rest/v1/perfis?on_conflict=user_id` levou `idioma_preferido == "pt"`. Em complemento, `tela_de_abertura_test.py:410-448` captura o corpo JSON real enviado pelo `QThread` de `TelaDeAbertura.solicitar_otp()`. | `uv run pytest editor/core/integracao_auth_supabase_test.py editor/views/tela_de_abertura_test.py` |
| **Ergonomia de UI, Unicode/RTL e Orçamento de Meio Frame (`< 8 ms`)** | `botao_traducoes_inline.py` e `widget_editor_traducoes.py` delegam RTL a `idioma_eh_rtl()` (`O(1)` em memória sobre `frozenset`, `< 1 µs`, zero I/O). Sem novas iterações sobre coleções grandes na UI thread (**validação anti-flaky de escala: N/A justificado**). | `botao_traducoes_inline_test.py`, `widget_editor_traducoes_test.py`, `serving/renderizador_resumo_pr_lib_test.py` |
| **Smoke Test Pós-Build (`editor/release_tools/smoke_test_pacote.py`)** | `ServidorAuthSupabaseLocal` (`smoke_test_pacote.py:157-161`) já intercepta o `POST /auth/v1/otp` disparado pelo binário real `EditorAresta --smoke-test` (Windows, macOS e Flatpak). Registrará `ultimo_payload_otp` e asserirá `ultimo_payload_otp.get("data") == {"idioma_preferido": "pt-BR"}` no passo de login OTP (`linha 937`), cobrindo o novo contrato OTP no binário empacotado. | `uv run pytest editor/release_tools/smoke_test_pacote_test.py` |
| **Robô Caótico (`editor/caos/`)** | **N/A justificado**: não introduz novos buffers, estados mutáveis do modelo Protobuf nem novas ações interativas no editor; `fabrica_dataset_caos.py:15` e `motor_robo_caotico_test.py` já exercitam `IDIOMA_ORIGINAL_PADRAO` e RTL sobre a aba de traduções. | Regressão de `editor/caos/fabrica_dataset_caos_test.py` |
| **Empacotamento PyInstaller & Flatpak (`editor/build.py`, `editor/EditorAresta.spec`, `editor/flatpak/`)** | `aresta_api` já é coletado integralmente em `pathex`, tarball e Flatpak; `aresta_api.openapi.generated.python.idiomas_oficiais` é módulo puro Python sem novo pacote raiz nem dependência nativa. | `editor/build_test.py` |
| **Medição Real de Cobertura em Worktree sob `AppData` + Guardiões CI** | `.coveragerc:10` omite `*/AppData/*`; localmente, para evitar falso negativo silencioso (`No data was collected`), a medição de cobertura usará um `--cov-config` temporário idêntico sem a linha `*/AppData/*`, validando contra os tetos de `tests/baseline_cobertura.json` (`cliente_auth_supabase.py`: 0 linhas e 0 branches descobertos; `traducoes_croqui.py <= 9`, `cliente_auth_supabase_fake.py <= 2`, `botao_traducoes_inline.py <= 4`, `widget_editor_traducoes.py <= 7` missing branches), além dos guardiões `tests/tipagem_estatica_test.py`, `tests/governanca_testes_test.py`, `tests/fronteiras_contratos_aresta_api_test.py` e `editor/arquitetura_mvc_test.py`. | `uv run pytest` + `tests.validador_cobertura` + guardiões CI |
